"""Safe image intake for uploads (builder menu now, base screenshots later).

1. Sniff the real type from magic bytes (the filename and Content-Type header are attacker-controlled).
2. Read width/height from the header WITHOUT decoding: blocks decompression bombs
   (a 50 KB PNG can claim 50000x50000 pixels = 7.5 GB of RAM once decoded).
3. Decode, downscale, re-encode as PNG: drops EXIF/GPS metadata and anything appended to the file.
"""
from __future__ import annotations

import struct

import cv2
import numpy as np
from fastapi import HTTPException

MAX_BYTES = 8_000_000
MAX_SIDE = 5000
MAX_PIXELS = 25_000_000
OUTPUT_MAX_SIDE = 1600  # what we send to Gemini / the detector

_JPEG_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def header_size(data: bytes, kind: str) -> tuple[int, int] | None:
    """(width, height) from the file header, or None if the header is malformed."""
    try:
        if kind == "png":
            if data[12:16] != b"IHDR":
                return None
            return struct.unpack(">II", data[16:24])
        if kind == "jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in _JPEG_SOF:
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                if marker in (0xD8, 0x01, 0xFF) or 0xD0 <= marker <= 0xD7:
                    i += 2 if marker != 0xFF else 1
                    continue
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
            return None
        if kind == "webp":
            chunk = data[12:16]
            if chunk == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if chunk == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
            if chunk == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    except struct.error:
        return None
    return None


def safe_image(data: bytes) -> bytes:
    """Validate an uploaded image and return a clean, downscaled PNG. Raises HTTPException."""
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "image too large (max 8 MB)")
    kind = sniff(data)
    if kind is None:
        raise HTTPException(415, "only PNG, JPEG or WEBP images are accepted")
    size = header_size(data, kind)
    if size is None:
        raise HTTPException(415, "image header is damaged")
    w, h = size
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE) or w * h > MAX_PIXELS:
        raise HTTPException(413, f"image dimensions too large (max {MAX_SIDE}px per side)")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None or img.shape[1] != w or img.shape[0] != h:
        raise HTTPException(415, "image could not be decoded")
    scale = OUTPUT_MAX_SIDE / max(w, h)
    if scale < 1:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    ok, out = cv2.imencode(".png", img)
    if not ok:
        raise HTTPException(500, "image re-encoding failed")
    return out.tobytes()
