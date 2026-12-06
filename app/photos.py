"""Download product photos on this computer and shrink them before upload.

The website server is small, so it only receives ready-made WebP files
(max 1000 px, usually 30–120 KB) instead of downloading and converting itself.
"""

from __future__ import annotations

import base64
import io
import logging
from typing import Callable

import httpx
from PIL import Image

from app.startech import USER_AGENT

logger = logging.getLogger(__name__)

MAX_SIDE = 1000
QUALITY = 82
MAX_DOWNLOAD = 10 * 1024 * 1024

Download = Callable[[str], bytes]


def http_download(url: str) -> bytes:
    with httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        if len(resp.content) > MAX_DOWNLOAD:
            raise ValueError("image too large")
        return resp.content


def to_webp(raw: bytes) -> bytes:
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        if img.mode in ("P", "LA") or (img.mode == "RGBA" and img.getextrema()[3][0] < 255):
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        img.save(out, "WEBP", quality=QUALITY, method=4)
        return out.getvalue()


def prepare_images(urls: list[str], *, download: Download | None = None, limit: int = 6) -> list[dict]:
    """Return [{"base64", "ext"}] for the photos that could be downloaded, in order."""
    download = download or http_download
    out: list[dict] = []
    for url in urls[: limit * 2]:
        if len(out) >= limit:
            break
        try:
            raw = download(url)
            webp = to_webp(raw)
        except Exception as exc:  # noqa: BLE001
            logger.warning("photo skipped %s: %s", url, exc)
            continue
        logger.debug("photo %s %d KB -> webp %d KB", url, len(raw) // 1024, len(webp) // 1024)
        out.append({"base64": base64.b64encode(webp).decode("ascii"), "ext": ".webp"})
    return out
