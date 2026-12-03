"""JPEG vs JPEG2000 battle. Framework-independent (no FastAPI imports).

ffmpeg runs in its own container, so every ffmpeg call is a job on the shared
volume, the same protocol as resize_with_ffmpeg in image_ops.py.
"""

import re
import shutil
import time
import uuid
from pathlib import Path

from services.image_ops import MEDIA_DIR, FFmpegError, InvalidImageError


class TargetUnreachableError(Exception):
    """A codec cannot reach the requested file size, even at its hardest setting."""


METRICS_FILTER = (
    "[0:v]format=rgb24,split[a1][a2];"
    "[1:v]format=rgb24,split[b1][b2];"
    "[a1][b1]ssim;[a2][b2]psnr"
)
PSNR_RE = re.compile(r"PSNR r:(\S+) g:(\S+) b:(\S+) average:(\S+)")
SSIM_RE = re.compile(r"SSIM R:(\S+) \(\S+\) G:(\S+) \(\S+\) B:(\S+) \(\S+\) All:(\S+)")


def _run(job: Path, args: list[str], timeout: float = 60.0) -> str:
    """Run one ffmpeg command in the worker container; return its stderr.

    Paths in `args` are relative to the job folder.
    """
    for name in ("done", "error"):                   # leftovers of the previous call
        (job / name).unlink(missing_ok=True)
    (job / "cmd").write_text("\n".join(args) + "\n")
    (job / "ready").touch()                          # signal the worker, always last

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if (job / "done").exists():
            return (job / "err").read_text()
        if (job / "error").exists():
            msg = (job / "err").read_text().strip()[-500:]
            raise InvalidImageError(f"FFmpeg could not process this file: {msg}")
        time.sleep(0.1)
    raise FFmpegError("ffmpeg container did not answer in time")


# higher param -> smaller file, for both codecs
def _encode_jpeg(job: Path, qscale: int) -> None:
    _run(job, ["-i", "input", "-q:v", str(qscale), "out.jpg"])


def _encode_j2k(job: Path, level: int) -> None:
    # -compression_level is multiplied by 2 internally (see S1 ex. 9)
    _run(job, ["-i", "input", "-c:v", "libopenjpeg", "-pix_fmt", "rgb24",
               "-compression_level", str(level), "out.jp2"])


def _fit(encode, job: Path, out_name: str, lo: int, hi: int, target_bytes: int):
    """Smallest param in [lo, hi] whose file is <= target (= best quality)."""
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        encode(job, mid)
        if (job / out_name).stat().st_size <= target_bytes:
            best, hi = mid, mid - 1
        else:
            lo = mid + 1
    if best is not None:
        encode(job, best)        # the file on disk is the last tried value, not the best
    return best


def _metrics(job: Path, distorted: str) -> dict:
    log = _run(job, ["-i", distorted, "-i", "input",
                     "-lavfi", METRICS_FILTER, "-f", "null", "-"])
    psnr, ssim = PSNR_RE.search(log), SSIM_RE.search(log)
    if not psnr or not ssim:
        raise FFmpegError("Could not parse PSNR/SSIM from ffmpeg output")

    def num(s: str) -> float:
        v = float(s)                                 # ffmpeg prints "inf" for identical images
        return 100.0 if v == float("inf") else v

    return {
        "psnr_db": {"r": num(psnr.group(1)), "g": num(psnr.group(2)),
                    "b": num(psnr.group(3)), "average": num(psnr.group(4))},
        "ssim": {"r": num(ssim.group(1)), "g": num(ssim.group(2)),
                 "b": num(ssim.group(3)), "all": num(ssim.group(4))},
    }


def run_battle(image_bytes: bytes, target_bytes: int) -> dict:
    if not image_bytes:
        raise InvalidImageError("Uploaded file is empty")

    job = MEDIA_DIR / uuid.uuid4().hex
    job.mkdir(parents=True)
    try:
        (job / "input").write_bytes(image_bytes)

        q = _fit(_encode_jpeg, job, "out.jpg", 2, 31, target_bytes)
        lvl = _fit(_encode_j2k, job, "out.jp2", 1, 500, target_bytes)
        if q is None or lvl is None:
            raise TargetUnreachableError("Target size too small: a codec cannot reach it")

        jpeg = {"qscale": q, "size_bytes": (job / "out.jpg").stat().st_size,
                **_metrics(job, "out.jpg")}
        j2k = {"compression_level": lvl, "size_bytes": (job / "out.jp2").stat().st_size,
               **_metrics(job, "out.jp2")}
    finally:
        shutil.rmtree(job, ignore_errors=True)       # no stale job folders

    return {
        "target_size_bytes": target_bytes,
        "jpeg": jpeg,
        "jpeg2000": j2k,
        "winner": {
            "psnr": "jpeg2000" if j2k["psnr_db"]["average"] > jpeg["psnr_db"]["average"] else "jpeg",
            "ssim": "jpeg2000" if j2k["ssim"]["all"] > jpeg["ssim"]["all"] else "jpeg",
        },
    }