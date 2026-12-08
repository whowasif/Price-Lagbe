"""System notifications when a run finishes (Windows toast, Linux notify-send).

Never raises: a notification that can't be shown is only logged.
Clicking the notification opens the run's page.
"""

from __future__ import annotations

import base64
import logging
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from xml.sax.saxutils import escape

logger = logging.getLogger(__name__)

APP_NAME = "Price Lagbe"
# Set on the Start-menu shortcut by the Windows installer, so toasts show "Price Lagbe".
APP_ID = "MISSolution.PriceLagbe"
# Works without an installer shortcut (portable zip); toasts then show "Windows PowerShell".
POWERSHELL_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def enabled() -> bool:
    return os.environ.get("PRICE_LAGBE_NO_NOTIFY", "") == "" and "pytest" not in sys.modules


# Set by the desktop launcher once it knows its port.
BASE_URL = ""


def base_url() -> str:
    return BASE_URL or f"http://127.0.0.1:{os.environ.get('PRICE_LAGBE_PORT') or 8741}"


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def _title(job) -> str:
    from app.ui import KINDS

    return KINDS.get(job.kind, {}).get("title", "Run")


def search_done(job) -> None:
    s = job.summary or {}
    if job.kind == "prices":
        body = f"{s.get('changes', 0)} price/stock change(s) to review · {s.get('check', 0)} to check · {s.get('notfound', 0)} not found."
    elif job.kind == "new":
        body = f"{s.get('new', 0)} new product(s) found · {s.get('maybe', 0)} to check · {s.get('exists', 0)} already on your website."
    else:
        body = f"{s.get('to_update', 0)} product(s) to update · {s.get('check', 0)} to check · {s.get('notfound', 0)} not found."
    if s.get("errors"):
        body += f" {len(s['errors'])} page(s) could not be read."
    send(f"{_title(job)}: search finished", body + " Click to review.", f"/jobs/{job.id}")


def search_failed(job) -> None:
    send(f"{_title(job)}: search failed", (job.error or "Something went wrong.") + " Click to see why.", f"/jobs/{job.id}")


def write_done(job, ok: int, bad: int) -> None:
    if bad:
        body = f"{ok} written to your website, {bad} failed. Click to see which."
    else:
        body = f"All {ok} written to your website."
    send(f"{_title(job)}: done", body, f"/jobs/{job.id}")


def interrupted(job, action: str, reason: str) -> None:
    if action == "stop":
        send(f"{_title(job)}: stopped", reason, f"/jobs/{job.id}")
    else:
        send(f"{_title(job)}: paused", reason + " Click to open it.", f"/jobs/{job.id}")


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------


def send(title: str, body: str, path: str = "/") -> None:
    if not enabled():
        return
    url = base_url() + path
    threading.Thread(target=_send, args=(title, body, url), daemon=True, name="notify").start()


def _send(title: str, body: str, url: str) -> None:
    try:
        if os.name == "nt":
            ok = _windows(title, body, url)
        elif sys.platform == "darwin":
            ok = False
        else:
            ok = _linux(title, body, url)
        if ok is not None:  # None: already logged
            logger.info("notification %s: %s — %s", "shown" if ok else "not shown", title, body)
    except Exception:  # noqa: BLE001
        logger.warning("notification failed: %s", title, exc_info=True)


def _icon() -> str:
    from app.paths import resource_path

    p = resource_path("assets", "icon.png")
    return str(p) if p.exists() else ""


def _linux(title: str, body: str, url: str) -> bool | None:
    exe = shutil.which("notify-send")
    if not exe:
        logger.info("notify-send not found (install libnotify-bin to get notifications)")
        return False
    from app.support import system_env

    args = [exe, "--app-name", APP_NAME, "--expire-time", "15000"]
    if _icon():
        args += ["--icon", _icon()]
    # --action waits until the notification is clicked or closed; prints the action name when clicked.
    with_action = args + ["--action", "open=Open", title, body]
    proc = subprocess.Popen(with_action, env=system_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        # Still on screen, waiting for a click: it was shown.
        logger.info("notification shown: %s — %s", title, body)
        try:
            out, _err = proc.communicate(timeout=1800)
        except subprocess.TimeoutExpired:
            proc.kill()
            return None
        if proc.returncode == 0 and out.strip() == "open":
            logger.info("notification clicked: opening %s", url)
            webbrowser.open(url)
        return None
    if proc.returncode == 0:
        out = proc.stdout.read() if proc.stdout else ""
        if out.strip() == "open":
            webbrowser.open(url)
        return True
    # Older notify-send without --action.
    out = subprocess.run(args + [title, body], env=system_env(), capture_output=True, text=True, timeout=30)
    return out.returncode == 0


def _installed_windows() -> bool:
    """True when started from the installer's folder (its Start-menu shortcut carries APP_ID)."""
    return bool(getattr(sys, "frozen", False)) and (Path(sys.executable).parent / "unins000.exe").exists()


def _windows(title: str, body: str, url: str) -> bool:
    app_id = APP_ID if _installed_windows() else POWERSHELL_APP_ID
    xml = (
        f'<toast activationType="protocol" launch="{escape(url)}">'
        f"<visual><binding template=\"ToastGeneric\"><text>{escape(title)}</text><text>{escape(body)}</text></binding></visual>"
        f'<actions><action content="Open" activationType="protocol" arguments="{escape(url)}"/></actions>'
        "</toast>"
    )
    script = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml(@'
{xml}
'@)
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app_id}').Show($toast)
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if out.returncode != 0:
        logger.warning("Windows notification failed: %s", (out.stderr or out.stdout)[-400:])
    return out.returncode == 0
