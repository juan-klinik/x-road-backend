"""Tests for the alert engine: rule fires + auto-resolves."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.alert import Alert, AlertStatus
from app.models.alert_rule import AlertCondition, AlertRule
from app.models.metric import Metric
from app.services.alert_engine import evaluate_rules

pytestmark = pytest.mark.asyncio


async def _add_rule(db) -> AlertRule:
    rule = AlertRule(
        name="cpu_high_test",
        metric_type="cpu",
        condition=AlertCondition.GT.value,
        threshold=80.0,
        duration_seconds=0,
        severity="warning",
        channels=[],
        is_active=True,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


async def _insert_metric(db, clinic_id, metric_type: str, value: float):
    await db.execute(
        pg_insert(Metric).values(
            [
                {
                    "time": datetime.now(timezone.utc),
                    "clinic_id": clinic_id,
                    "metric_type": metric_type,
                    "value": value,
                    "extra": {},
                }
            ]
        )
    )
    await db.commit()


async def test_alert_engine_creates_then_resolves(clinic_with_key, db):
    clinic, _ = clinic_with_key
    await _add_rule(db)

    # 1. Insert a metric above threshold => alert fires
    await _insert_metric(db, clinic.id, "cpu", 95.0)
    await evaluate_rules()

    alerts = (
        await db.execute(select(Alert).where(Alert.clinic_id == clinic.id))
    ).scalars().all()
    assert len(alerts) == 1
    assert alerts[0].status == AlertStatus.ACTIVE.value

    # 2. Insert a metric below threshold => alert resolves
    await _insert_metric(db, clinic.id, "cpu", 20.0)
    await evaluate_rules()

    await db.refresh(alerts[0])
    assert alerts[0].status == AlertStatus.RESOLVED.value
    assert alerts[0].resolved_at is not None


async def test_alert_engine_no_duplicate_active(clinic_with_key, db):
    clinic, _ = clinic_with_key
    await _add_rule(db)

    await _insert_metric(db, clinic.id, "cpu", 99.0)
    await evaluate_rules()
    await evaluate_rules()  # second pass should be a no-op
    await evaluate_rules()

    alerts = (
        await db.execute(select(Alert).where(Alert.clinic_id == clinic.id))
    ).scalars().all()
    assert len(alerts) == 1
