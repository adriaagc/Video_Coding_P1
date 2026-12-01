from pathlib import Path
import subprocess
import tempfile
from typing import Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, Response, UploadFile

from app.schemas import ChromaMode, JPEGEncodeOutput, RGBInput, YUVOutput
from services.color_translator import ColorTranslator
from services.dct import DCT8x8
from services.jpeg import mini_jpeg
from services.metrics import PSNR

app = FastAPI(title="Practice 1 - Video Coding API")
translator = ColorTranslator()


def _decode_upload_to_rgb(raw_bytes: bytes) -> np.ndarray:
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise HTTPException(status_code=400, detail="Invalid image file")
    return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)


def _encode_rgb_to_png(img_rgb: np.ndarray) -> bytes:
    img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".png", img_bgr)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to encode output image")
    return buf.tobytes()


@app.get("/health")
def health_check():
    return {"status": "ok"}


# 1) POST /color/rgb-to-yuv -> JSON in, JSON out
@app.post("/color/rgb-to-yuv", response_model=YUVOutput)
def rgb_to_yuv(payload: RGBInput):
    rgb_pixel = np.array([[[payload.r, payload.g, payload.b]]], dtype=np.float32)
    yuv_pixel = translator.rgb_to_yuv(rgb_pixel)
    y, u, v = yuv_pixel[0, 0]
    return YUVOutput(y=float(y), u=float(u), v=float(v))


# 2) POST /image/resize -> upload image, get resized image back
@app.post(
    "/image/resize",
    responses={200: {"content": {"image/png": {}}}},
    response_class=Response,
)
async def resize_image(
    file: UploadFile = File(...),
    width: int = Query(..., gt=0, description="Target width in pixels"),
    height: int = Query(..., gt=0, description="Target height in pixels"),
    sws_flag: Optional[str] = Query(
        None, description="Optional FFmpeg scaling algorithm (e.g., bicubic, gauss)"
    ),
):
    raw_bytes = await file.read()
    suffix = Path(file.filename or "input.png").suffix or ".png"

    with tempfile.TemporaryDirectory() as tmpdir:
        in_path = Path(tmpdir) / f"input{suffix}"
        out_path = Path(tmpdir) / "output.png"
        in_path.write_bytes(raw_bytes)

        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(in_path),
            "-vf",
            f"scale={width}:{height}",
        ]
        if sws_flag:
            command.extend(["-sws_flags", sws_flag])
        command.append(str(out_path))

        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0 or not out_path.exists():
            raise HTTPException(
                status_code=500,
                detail=f"FFmpeg failed to resize image: {result.stderr.strip()}",
            )

        return Response(content=out_path.read_bytes(), media_type="image/png")


# 3) POST /image/chroma -> upload image, choose 4:4:4 / 4:2:2 / 4:2:0, get it back
@app.post(
    "/image/chroma",
    responses={200: {"content": {"image/png": {}}}},
    response_class=Response,
)
async def chroma_subsampling(
    file: UploadFile = File(...),
    mode: ChromaMode = Query(ChromaMode.yuv420, description="Chroma subsampling mode"),
):
    raw_bytes = await file.read()
    img_rgb = _decode_upload_to_rgb(raw_bytes)
    yuv = translator.rgb_to_yuv(img_rgb)

    h, w = yuv.shape[:2]
    if mode == ChromaMode.yuv422:
        sub_w, sub_h = max(1, w // 2), h
    elif mode == ChromaMode.yuv420:
        sub_w, sub_h = max(1, w // 2), max(1, h // 2)
    else:  # 4:4:4 -> no subsampling
        sub_w, sub_h = w, h

    if (sub_w, sub_h) != (w, h):
        for ch in (1, 2):  # U (Cb) and V (Cr) channels
            down = cv2.resize(yuv[:, :, ch], (sub_w, sub_h), interpolation=cv2.INTER_AREA)
            yuv[:, :, ch] = cv2.resize(down, (w, h), interpolation=cv2.INTER_LINEAR)

    reconstructed_rgb = np.clip(translator.yuv_to_rgb(yuv), 0, 255).astype(np.uint8)
    return Response(content=_encode_rgb_to_png(reconstructed_rgb), media_type="image/png")


# 4) POST /jpeg/encode -> mini-JPEG returning size and PSNR
@app.post("/jpeg/encode", response_model=JPEGEncodeOutput)
async def jpeg_encode(
    file: UploadFile = File(...),
    quality: int = Query(50, ge=1, le=100, description="JPEG quantization quality (1-100)"),
):
    raw_bytes = await file.read()
    original_rgb = _decode_upload_to_rgb(raw_bytes)

    dct8x8 = DCT8x8(quality=quality)
    rle_encoding, decoded_rgb = mini_jpeg(original_rgb, dct8x8, translator)

    reconstructed_rgb = np.clip(decoded_rgb, 0, 255).astype(np.uint8)
    psnr_value = float(PSNR(original_rgb, reconstructed_rgb))

    flat_rle = [(int(val), int(cnt)) for block in rle_encoding for val, cnt in block]
    codec = dct8x8.huffman_encoder(flat_rle)
    encoded_bytes = codec.encode(flat_rle)

    return JPEGEncodeOutput(
        original_size_bytes=len(raw_bytes),
        encoded_size_bytes=len(encoded_bytes),
        psnr_db=round(psnr_value, 4),
    )