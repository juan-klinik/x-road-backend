"""Metric ingestion + per-clinic latest cache."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.redis import cache_set_json, get_redis
from app.models.clinic import Clinic
from app.models.metric import Metric
from app.schemas.metric import MetricIn

logger = get_logger(__name__)

LATEST_TTL_SECONDS = 90  # per spec: "cache del estado actual de cada clínica TTL 90s"


def _normalize(items: List[MetricIn], clinic_id) -> list[dict]:
    out: list[dict] = []
    seen: set[tuple] = set()
    now = datetime.now(timezone.utc)

    for m in items:
        ts = m.timestamp or now
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        key = (ts, clinic_id, m.metric_type)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "time": ts,
                "clinic_id": clinic_id,
                "metric_type": m.metric_type,
                "value": float(m.value),
                "extra": m.metadata or {},
            }
        )
    return out


async def ingest_metrics(
    db: AsyncSession, clinic: Clinic, items: List[MetricIn]
) -> int:
    """Bulk-insert metrics. Conflicts on (time, clinic_id, metric_type) update value."""
    if not items:
        return 0

    rows = _normalize(items, clinic.id)
    if not rows:
        return 0

    stmt = pg_insert(Metric).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["time", "clinic_id", "metric_type"],
        set_={
            "value": stmt.excluded.value,
            "extra": stmt.excluded.extra,
        },
    )
    await db.execute(stmt)
    await db.commit()

    # Update Redis "latest" cache for this clinic
    try:
        latest = {}
        for row in rows:
            latest[row["metric_type"]] = {
                "value": row["value"],
                "time": row["time"].isoformat(),
                "metadata": row["extra"],
            }
        await cache_set_json(
            f"clinic:{clinic.code}:latest", latest, ttl_seconds=LATEST_TTL_SECONDS
        )
        await cache_set_json(
            f"clinic:{clinic.code}:last_seen",
            datetime.now(timezone.utc).isoformat(),
            ttl_seconds=LATEST_TTL_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("metric_cache_update_failed", error=str(exc))

    logger.info(
        "metrics_ingested",
        clinic_code=clinic.code,
        count=len(rows),
    )
    return len(rows)
