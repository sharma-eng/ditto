from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image, ImageOps

from poster.config import VISION_MAX_LONG_EDGE

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def list_user_photos(user_dir: Path) -> list[Path]:
    files: list[Path] = []
    for p in user_dir.iterdir():
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES:
            files.append(p)
    return sorted(files, key=lambda x: x.name.lower())


def load_image_rgb(path: Path) -> Image.Image:
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    return im.convert("RGB")


def resize_for_vision(im: Image.Image) -> Image.Image:
    w, h = im.size
    long_edge = max(w, h)
    if long_edge <= VISION_MAX_LONG_EDGE:
        return im
    scale = VISION_MAX_LONG_EDGE / long_edge
    nw = max(1, int(w * scale))
    nh = max(1, int(h * scale))
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def pil_to_jpeg_base64(im: Image.Image, quality: int = 85) -> str:
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def image_message_part(b64: str) -> dict:
    return {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
    }
