"""APScheduler weekly job — reloadable from settings without restart."""

from __future__ import annotations

import logging
from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_run_callable: Callable[[], None] | None = None

WEEKDAY_MAP = {
    "mon": "mon",
    "tue": "tue",
    "wed": "wed",
    "thu": "thu",
    "fri": "fri",
    "sat": "sat",
    "sun": "sun",
}


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler()
    return _scheduler


def start_scheduler(run_callable: Callable[[], None], schedule: dict) -> None:
    global _run_callable
    _run_callable = run_callable
    sched = get_scheduler()
    if not sched.running:
        sched.start()
    reload_schedule(schedule)


def reload_schedule(schedule: dict) -> None:
    sched = get_scheduler()
    if _run_callable is None:
        return
    job_id = "weekly_price_sync"
    try:
        sched.remove_job(job_id)
    except Exception:  # noqa: BLE001
        pass
    day = WEEKDAY_MAP.get(str(schedule.get("weekday", "sun")).lower()[:3], "sun")
    hour = int(schedule.get("hour", 2))
    minute = int(schedule.get("minute", 0))
    tz = schedule.get("timezone") or "Asia/Dhaka"
    trigger = CronTrigger(day_of_week=day, hour=hour, minute=minute, timezone=tz)
    sched.add_job(_run_callable, trigger=trigger, id=job_id, replace_existing=True)
    logger.info("Scheduler set to %s %02d:%02d %s", day, hour, minute, tz)


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
