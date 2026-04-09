"""Periodic cleanup of old metrics using TimescaleDB drop_chunks."""
from __future__ import annotations

from sqlalchemy import text

from app.config import settings
from app.core.logging import get_logger
from app.database import AsyncSessionLocal

logger = get_logger(__name__)


async def cleanup_old_metrics_job() -> None:
    """Drop chunks older than METRIC_RETENTION_DAYS."""
    interval = f"{settings.METRIC_RETENTION_DAYS} days"
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "SELECT drop_chunks('metrics', older_than => INTERVAL :iv)"
                ).bindparams(iv=interval)
            )
            await db.commit()
            logger.info("metrics_cleanup_done", retention=interval)
    except Exception as exc:  # noqa: BLE001
        logger.warning("metrics_cleanup_failed", error=str(exc))
