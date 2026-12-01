"""Image helpers used by the API (no FastAPI imports).

These functions raise plain Python exceptions; the API layer decides which
HTTP status code each one maps to.
"""

import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


class InvalidImageError(ValueError):
    """The uploaded data is empty, is not an image, or cannot be processed."""


class FFmpegError(RuntimeError):
    """FFmpeg is missing, timed out, or otherwise unusable (server-side problem)."""


# (horizontal, vertical) subsampling factor of the chroma planes for each mode
CHROMA_FACTORS = {
    "4:4:4": (1, 1),   # no subsampling
    "4:2:2": (2, 1),   # half horizontal resolution
    "4:2:0": (2, 2),   # half horizontal and half vertical resolution
}


def decode_image_rgb(raw_bytes: bytes) -> np.ndarray:
    """Decode an uploaded image file (JPEG, PNG, ...) into an HxWx3 uint8 RGB array."""
    if not raw_bytes:
        raise InvalidImageError("Uploaded file is empty")
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)   # OpenCV decodes to BGR
    if img_bgr is None:
        raise InvalidImageError("Invalid image file")
    return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)


def encode_png(img_rgb: np.ndarray) -> bytes:
    """Encode an HxWx3 uint8 RGB array as PNG bytes."""
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("Failed to encode output image")
    return buf.tobytes()


def subsample_chroma(yuv: np.ndarray, mode: str) -> np.ndarray:
    """Simulate chroma subsampling on an HxWx3 YUV array.

    U and V are downsampled to the size required by `mode` and then upsampled
    back to full size, so the result keeps the original shape but shows the
    loss of colour detail. Y is untouched. Returns a new array.
    """
    try:
        factor_x, factor_y = CHROMA_FACTORS[mode]
    except KeyError:
        raise ValueError(f"Unknown chroma mode {mode!r}; expected one of {list(CHROMA_FACTORS)}")

    out = yuv.copy()
    h, w = yuv.shape[:2]
    # ceil division so odd sizes keep their last column/row of chroma
    sub_w = max(1, -(-w // factor_x))
    sub_h = max(1, -(-h // factor_y))

    if (sub_w, sub_h) != (w, h):
        for ch in (1, 2):  # U (Cb) and V (Cr)
            down = cv2.resize(yuv[:, :, ch], (sub_w, sub_h), interpolation=cv2.INTER_AREA)
            out[:, :, ch] = cv2.resize(down, (w, h), interpolation=cv2.INTER_LINEAR)
    return out


def resize_with_ffmpeg(
    raw_bytes: bytes,
    width: int,
    height: int,
    sws_flag: Optional[str] = None,
    timeout: float = 60.0,
) -> bytes:
    """Resize an image to width x height with FFmpeg and return it as PNG bytes."""
    if not raw_bytes:
        raise InvalidImageError("Uploaded file is empty")

    with tempfile.TemporaryDirectory() as tmpdir:
        in_path = Path(tmpdir) / "input"          # FFmpeg detects the format from the content
        out_path = Path(tmpdir) / "output.png"
        in_path.write_bytes(raw_bytes)

        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(in_path),
            "-vf", f"scale={width}:{height}",
        ]
        if sws_flag:
            command.extend(["-sws_flags", sws_flag])
        command.append(str(out_path))

        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise FFmpegError("ffmpeg executable not found on the server")
        except subprocess.TimeoutExpired:
            raise FFmpegError("ffmpeg timed out while resizing the image")

        if result.returncode != 0 or not out_path.exists():
            raise InvalidImageError(f"FFmpeg could not resize this file: {result.stderr.strip()}")

        return out_path.read_bytes()