"""APScheduler wrapper that hosts background jobs.

Started/stopped from FastAPI's lifespan. Uses AsyncIOScheduler so all jobs
share the application's event loop.
"""
from __future__ import annotations

from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_scheduler: Optional[AsyncIOScheduler] = None


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        return

    # Lazy imports avoid circulars at module import time
    from app.services.alert_engine import evaluate_rules_job
    from app.services.dashboard_service import refresh_dashboard_cache_job
    from app.tasks.cleanup import cleanup_old_metrics_job

    scheduler = AsyncIOScheduler(timezone="UTC")

    scheduler.add_job(
        evaluate_rules_job,
        trigger=IntervalTrigger(seconds=settings.ALERT_ENGINE_INTERVAL_SECONDS),
        id="alert_engine",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.add_job(
        refresh_dashboard_cache_job,
        trigger=IntervalTrigger(seconds=settings.DASHBOARD_REFRESH_INTERVAL_SECONDS),
        id="dashboard_cache",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.add_job(
        cleanup_old_metrics_job,
        trigger=CronTrigger(hour=3, minute=15),  # daily at 03:15 UTC
        id="cleanup_metrics",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )

    scheduler.start()
    _scheduler = scheduler
    logger.info("scheduler_started")


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is None:
        return
    try:
        _scheduler.shutdown(wait=False)
    except Exception:  # noqa: BLE001
        pass
    _scheduler = None
    logger.info("scheduler_stopped")
