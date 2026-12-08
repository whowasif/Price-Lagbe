"""Debug log: logs/price-lagbe.log (rotates at 2 MB, keeps 5 old files).

Records every StarTech page read, every website API call (never the access key or
photo data), each matching decision and each write result, so a test run can be
checked afterwards.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.paths import data_dir

LOG_DIR = Path(os.environ.get("PRICE_LAGBE_LOG_DIR") or data_dir() / "logs")
LOG_FILE = LOG_DIR / "price-lagbe.log"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)-16s %(message)s"

_configured = False


def setup_logging() -> None:
    global _configured
    if _configured:
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=9, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler.setLevel(logging.DEBUG)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.DEBUG)
    app_logger.addHandler(handler)
    _configured = True


def tail(lines: int = 400) -> str:
    if not LOG_FILE.exists():
        return ""
    with LOG_FILE.open("rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - 400_000))
        data = f.read().decode("utf-8", errors="replace")
    return "\n".join(data.splitlines()[-lines:])
