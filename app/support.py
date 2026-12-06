"""Support file: one zip with the logs and basic facts, safe to send for help.

Contains the debug logs, the app version, the operating system, the website
address and the last runs. Never contains the access key (it is also removed
from the text if it ever appeared).
"""

from __future__ import annotations

import io
import json
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import __version__
from app.logsetup import LOG_DIR
from app.models import Job
from app.paths import data_dir, is_frozen, read_saved_key
from app.settings_store import get_pages, get_website


def _secrets() -> list[str]:
    values = [read_saved_key(), os.environ.get("STORE_API_TOKEN", "")]
    return [v for v in values if v and len(v) >= 4]


def _redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, "[access key removed]")
    return text


def system_info(db: Session) -> dict:
    website = get_website(db)
    return {
        "app_version": __version__,
        "created": datetime.now(timezone.utc).isoformat(),
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "packaged_program": is_frozen(),
        "data_folder": str(data_dir()),
        "log_folder": str(LOG_DIR),
        "website": website.get("base_url"),
        "access_key_set": bool(read_saved_key() or os.environ.get("STORE_API_TOKEN")),
        "startech_category_pages": len(get_pages(db).get("startech", {})),
    }


def build_zip(db: Session) -> bytes:
    secrets = _secrets()
    info = system_info(db)
    runs = [
        {
            "id": j.id,
            "kind": j.kind,
            "status": j.status,
            "categories": j.category_names,
            "summary": j.summary,
            "error": j.error,
            "created": j.created_at.isoformat() if j.created_at else None,
            "written": j.written_at.isoformat() if j.written_at else None,
        }
        for j in db.query(Job).order_by(Job.id.desc()).limit(30).all()
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.json", json.dumps(info, indent=2, ensure_ascii=False))
        z.writestr("recent-runs.json", _redact(json.dumps(runs, indent=2, ensure_ascii=False, default=str), secrets))
        if LOG_DIR.exists():
            for path in sorted(LOG_DIR.glob("price-lagbe.log*")):
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                z.writestr(f"logs/{path.name}", _redact(text, secrets))
    return buf.getvalue()


def open_folder(path) -> bool:
    """Open a folder in the system file manager (this computer only)."""
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            # A real file manager first (some systems open folders with a search tool by default).
            for cmd in ("thunar", "nautilus", "nemo", "caja", "dolphin", "pcmanfm-qt", "pcmanfm", "xdg-open"):
                exe = shutil.which(cmd)
                if exe:
                    subprocess.Popen([exe, str(path)], env=system_env(), stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    return True
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


def system_env() -> dict:
    """Environment for starting other programs: without the packaged program's own libraries.

    The Linux build sets LD_LIBRARY_PATH to its bundled libraries; a file manager started with it crashes.
    """
    env = dict(os.environ)
    for var in ("LD_LIBRARY_PATH", "LD_PRELOAD"):
        orig = env.pop(var + "_ORIG", None)
        if orig is not None:
            env[var] = orig
        elif getattr(sys, "frozen", False):
            env.pop(var, None)
    return env
