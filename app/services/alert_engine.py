"""Alert evaluation engine.

Runs periodically (default every 30s). For every active rule, checks the
latest metric of every clinic and either:

- Creates a new Alert if the rule fires and no active alert exists for the
  same (clinic, rule) tuple — also publishes 'alert.created' on Redis pub/sub.
- Resolves the active Alert if the condition no longer holds — publishes
  'alert.resolved'.

Best-effort. Notifications run async without blocking the engine.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.redis import publish_event
from app.database import AsyncSessionLocal
from app.models.alert import Alert, AlertStatus
from app.models.alert_rule import AlertCondition, AlertRule
from app.models.clinic import Clinic
from app.models.metric import Metric
from app.services.notification import dispatch_alert

logger = get_logger(__name__)

EVENT_CHANNEL = "events"


def _condition_holds(
    condition: str, value: Optional[float], threshold: float
) -> bool:
    if condition == AlertCondition.ABSENT.value:
        return value is None
    if value is None:
        return False
    if condition == AlertCondition.GT.value:
        return value > threshold
    if condition == AlertCondition.LT.value:
        return value < threshold
    if condition == AlertCondition.EQ.value:
        return value == threshold
    return False


async def _latest_metric(
    db: AsyncSession, clinic_id, metric_type: str
) -> Optional[Metric]:
    result = await db.execute(
        select(Metric)
        .where(Metric.clinic_id == clinic_id)
        .where(Metric.metric_type == metric_type)
        .order_by(Metric.time.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _active_alert(
    db: AsyncSession, clinic_id, rule_id
) -> Optional[Alert]:
    result = await db.execute(
        select(Alert)
        .where(Alert.clinic_id == clinic_id)
        .where(Alert.rule_id == rule_id)
        .where(Alert.status != AlertStatus.RESOLVED.value)
        .order_by(Alert.triggered_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _format_message(rule: AlertRule, clinic: Clinic, value: Optional[float]) -> str:
    if rule.condition == AlertCondition.ABSENT.value:
        return f"{rule.name}: metric '{rule.metric_type}' missing for clinic {clinic.code}"
    value_str = f"{value:.2f}" if value is not None else "n/a"
    return (
        f"{rule.name}: clinic {clinic.code} reported {rule.metric_type}="
        f"{value_str} (condition: {rule.condition} {rule.threshold})"
    )


async def _evaluate_rule_for_clinic(
    db: AsyncSession, rule: AlertRule, clinic: Clinic
) -> None:
    metric = await _latest_metric(db, clinic.id, rule.metric_type)
    now = datetime.now(timezone.utc)

    # For ABSENT condition we also enforce the duration window
    if rule.condition == AlertCondition.ABSENT.value:
        if metric is not None:
            window = timedelta(seconds=max(rule.duration_seconds, 1))
            condition_fires = (now - metric.time) > window
        else:
            condition_fires = True
        value: Optional[float] = None if metric is None else float(metric.value)
    else:
        value = float(metric.value) if metric is not None else None
        condition_fires = _condition_holds(rule.condition, value, rule.threshold)

    existing = await _active_alert(db, clinic.id, rule.id)

    if condition_fires:
        if existing is not None:
            return  # already alerting

        message = _format_message(rule, clinic, value)
        alert = Alert(
            clinic_id=clinic.id,
            rule_id=rule.id,
            severity=rule.severity,
            status=AlertStatus.ACTIVE.value,
            message=message,
            triggered_at=now,
            notified_channels=[],
        )
        db.add(alert)
        await db.flush()
        alert_id = alert.id
        await db.commit()

        await publish_event(
            EVENT_CHANNEL,
            {
                "type": "alert.created",
                "alert_id": str(alert_id),
                "clinic_code": clinic.code,
                "severity": rule.severity,
                "message": message,
                "triggered_at": now.isoformat(),
            },
        )

        # Fire-and-forget notification dispatch
        asyncio.create_task(
            _notify_and_record(
                alert_id=alert_id,
                channels=list(rule.channels or []),
                severity=rule.severity,
                title=f"{clinic.name} — {rule.name}",
                body=message,
            )
        )
    else:
        if existing is None:
            return
        existing.status = AlertStatus.RESOLVED.value
        existing.resolved_at = now
        await db.commit()
        await publish_event(
            EVENT_CHANNEL,
            {
                "type": "alert.resolved",
                "alert_id": str(existing.id),
                "clinic_code": clinic.code,
                "resolved_at": now.isoformat(),
            },
        )


async def _notify_and_record(
    *, alert_id, channels: list[str], severity: str, title: str, body: str
) -> None:
    try:
        delivered = await dispatch_alert(
            channels=channels, severity=severity, title=title, body=body
        )
        if not delivered:
            return
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Alert).where(Alert.id == alert_id))
            alert = result.scalar_one_or_none()
            if alert is not None:
                alert.notified_channels = delivered
                await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("notification_dispatch_failed", error=str(exc))


async def evaluate_rules() -> int:
    """One pass over all active rules and clinics. Returns # rule evaluations."""
    count = 0
    try:
        async with AsyncSessionLocal() as db:
            rules = (
                await db.execute(
                    select(AlertRule).where(AlertRule.is_active.is_(True))
                )
            ).scalars().all()
            clinics = (
                await db.execute(
                    select(Clinic).where(Clinic.is_active.is_(True))
                )
            ).scalars().all()

            for rule in rules:
                for clinic in clinics:
                    await _evaluate_rule_for_clinic(db, rule, clinic)
                    count += 1
    except Exception as exc:  # noqa: BLE001
        logger.error("alert_engine_pass_failed", error=str(exc))
    return count


async def evaluate_rules_job() -> None:
    n = await evaluate_rules()
    logger.debug("alert_engine_pass", evaluations=n)
