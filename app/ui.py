"""Words and small formatting helpers shared by the pages."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.models import (
    FAILED,
    G_CHANGE,
    G_CHECK,
    G_EXISTS,
    G_MAYBE,
    G_NEW,
    G_NOTFOUND,
    G_SAME,
    G_UPDATE,
    KIND_FIX,
    KIND_NEW,
    KIND_PRICES,
    PAUSED,
    READY,
    SEARCHING,
    STOPPED,
    WRITING,
)

DHAKA = ZoneInfo("Asia/Dhaka")

KINDS = {
    KIND_PRICES: {
        "title": "Update prices",
        "verb": "Update prices",
        "lead": "Compare your website's prices with StarTech, then approve the changes you want.",
        "approve": "Update selected on website",
    },
    KIND_NEW: {
        "title": "Find new products",
        "verb": "Find new products",
        "lead": "Find StarTech products your website doesn't have yet, then add the ones you choose — with all photos and specs.",
        "approve": "Add selected to website",
    },
    KIND_FIX: {
        "title": "Fix product details",
        "verb": "Fix product details",
        "lead": "Bring your existing products' specs, brand and photos in line with StarTech, product by product.",
        "approve": "Update selected on website",
    },
}

# group -> (tab label, tone, can be approved, explanation)
GROUPS = {
    G_CHANGE: ("Price changes", "info", True, "Price or stock on StarTech differs from your website."),
    G_CHECK: ("Please check", "need", True, "Probably the same product, but the names differ. Check before approving."),
    G_SAME: ("No change", "muted", False, "Already the same as StarTech."),
    G_NOTFOUND: ("Not found", "muted", False, "Not found on StarTech in these categories."),
    G_NEW: ("New", "ok", True, "Not on your website."),
    G_MAYBE: ("Maybe duplicates", "wait", True, "A similar product is already on your website. Add as new or link to it."),
    G_EXISTS: ("Already on website", "muted", False, "Already on your website."),
    G_UPDATE: ("Details to update", "info", True, "StarTech has different specs, brand or photos."),
}

GROUP_ORDER = {
    KIND_PRICES: [G_CHANGE, G_CHECK, G_SAME, G_NOTFOUND],
    KIND_NEW: [G_NEW, G_MAYBE, G_EXISTS],
    KIND_FIX: [G_UPDATE, G_CHECK, G_SAME, G_NOTFOUND],
}

JOB_STATUS = {
    SEARCHING: ("Searching…", "info"),
    READY: ("Ready", "ok"),
    WRITING: ("Writing…", "info"),
    PAUSED: ("Paused", "wait"),
    STOPPED: ("Stopped", "muted"),
    FAILED: ("Failed", "bad"),
}


def taka(value) -> str:
    if value is None or value == "":
        return "—"
    try:
        return "৳" + f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "—"


def local_time(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(DHAKA).strftime("%d %b %Y, %I:%M %p")


def ago(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    secs = int((datetime.now(timezone.utc) - dt).total_seconds())
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        h = secs // 3600
        return f"{h} hour{'s' if h != 1 else ''} ago"
    d = secs // 86400
    return f"{d} day{'s' if d != 1 else ''} ago"


def age_hours(dt: datetime | None) -> float:
    if not dt:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 3600


def change_pct(old, new) -> str:
    try:
        old_f, new_f = float(old), float(new)
    except (TypeError, ValueError):
        return ""
    if not old_f:
        return ""
    pct = (new_f - old_f) / old_f * 100
    return f"{'+' if pct > 0 else ''}{pct:.1f}%"


def status_label(code: str) -> str:
    from app.startech import STATUS_LABELS

    return STATUS_LABELS.get(code or "", code or "")


def register(env) -> None:
    from app.jobs import mis_status, shop_status

    env.globals.update(
        shop_status=shop_status,
        mis_status=mis_status,
        status_label=status_label,
        KINDS=KINDS,
        GROUPS=GROUPS,
        GROUP_ORDER=GROUP_ORDER,
        JOB_STATUS=JOB_STATUS,
        taka=taka,
        local_time=local_time,
        ago=ago,
        change_pct=change_pct,
    )
