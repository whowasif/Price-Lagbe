"""SMTP report mailer — missing config never fails the run."""

from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from app.config import getenv_token

logger = logging.getLogger(__name__)


def email_configured(cfg: dict[str, Any]) -> bool:
    if not cfg.get("enabled"):
        return False
    return bool(
        cfg.get("smtp_host")
        and cfg.get("from_address")
        and cfg.get("to_address")
    )


def send_report_email(cfg: dict[str, Any], subject: str, html_body: str) -> tuple[bool, str]:
    if not email_configured(cfg):
        return False, "email not configured; report not sent"
    host = cfg.get("smtp_host") or ""
    port = int(cfg.get("smtp_port") or 587)
    user = cfg.get("smtp_user") or ""
    password = getenv_token(cfg.get("smtp_password_env") or "SMTP_PASSWORD")
    from_addr = cfg.get("from_address") or ""
    to_addr = cfg.get("to_address") or ""
    use_tls = bool(cfg.get("use_tls", True))

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            if use_tls:
                smtp.starttls()
            if user:
                smtp.login(user, password)
            smtp.sendmail(from_addr, [to_addr], msg.as_string())
        return True, "email sent"
    except Exception as exc:  # noqa: BLE001
        logger.exception("SMTP send failed")
        return False, f"email failed: {exc}"
