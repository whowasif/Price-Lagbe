"""Where Price Lagbe keeps its files on each system.

Desktop program (Windows / Linux): a per-user folder
  Windows: %APPDATA%\\PriceLagbe
  Linux:   $XDG_DATA_HOME/pricelagbe  (usually ~/.local/share/pricelagbe)
Developer run from the source folder: the source folder itself (unchanged).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "PriceLagbe"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def user_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / APP_NAME
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME.lower()


def data_dir() -> Path:
    """Folder for the database, the saved access key and logs."""
    override = os.environ.get("PRICE_LAGBE_DATA_DIR")
    if override:
        path = Path(override)
    elif is_frozen():
        path = user_data_dir()
    else:
        path = Path(__file__).resolve().parent.parent
    path.mkdir(parents=True, exist_ok=True)
    return path


def key_file() -> Path:
    return data_dir() / "access_key.txt"


def read_saved_key() -> str:
    try:
        return key_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_key(value: str) -> None:
    path = key_file()
    value = value.strip()
    if not value:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    path.write_text(value, encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # only this user can read it (no effect on Windows)
    except OSError:
        pass


def resource_path(*parts: str) -> Path:
    """A file shipped with the program (icons etc.)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)
