"""Alerts CRUD + alert rules management."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db, require_admin
from app.models.alert import Alert, AlertStatus
from app.models.alert_rule import AlertRule
from app.models.user import User
from app.schemas.alert import AlertPatch, AlertRead, AlertRuleCreate, AlertRuleRead

router = APIRouter()


@router.get("/alerts", response_model=List[AlertRead])
async def list_alerts(
    clinic_id: Optional[uuid.UUID] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status_: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=200, le=1000),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[Alert]:
    stmt = select(Alert)
    if clinic_id:
        stmt = stmt.where(Alert.clinic_id == clinic_id)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if status_:
        stmt = stmt.where(Alert.status == status_)
    stmt = stmt.order_by(Alert.triggered_at.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


@router.patch("/alerts/{alert_id}", response_model=AlertRead)
async def patch_alert(
    alert_id: uuid.UUID,
    payload: AlertPatch,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Alert:
    result = await db.execute(select(Alert).where(Alert.id == alert_id))
    alert = result.scalar_one_or_none()
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found"
        )

    now = datetime.now(timezone.utc)
    if payload.status == AlertStatus.ACKNOWLEDGED.value:
        alert.status = AlertStatus.ACKNOWLEDGED.value
        alert.acknowledged_at = now
    elif payload.status == AlertStatus.RESOLVED.value:
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_at = now
        if alert.acknowledged_at is None:
            alert.acknowledged_at = now
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="status must be 'acknowledged' or 'resolved'",
        )

    await db.commit()
    await db.refresh(alert)
    return alert


@router.get("/alerts/rules", response_model=List[AlertRuleRead])
async def list_rules(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[AlertRule]:
    return list(
        (await db.execute(select(AlertRule).order_by(AlertRule.name))).scalars().all()
    )


@router.post(
    "/alerts/rules",
    response_model=AlertRuleRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_rule(
    payload: AlertRuleCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> AlertRule:
    rule = AlertRule(
        name=payload.name,
        metric_type=payload.metric_type,
        condition=payload.condition,
        threshold=payload.threshold,
        duration_seconds=payload.duration_seconds,
        severity=payload.severity,
        channels=payload.channels,
        is_active=payload.is_active,
    )
    db.add(rule)
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not create rule: {exc}",
        )
    await db.refresh(rule)
    return rule
