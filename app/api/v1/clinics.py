"""Clinic CRUD + historical metrics endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db
from app.models.clinic import Clinic
from app.models.metric import Metric
from app.models.user import User
from app.schemas.clinic import ClinicRead
from app.schemas.metric import MetricRead

router = APIRouter()


@router.get("", response_model=List[ClinicRead])
async def list_clinics(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[Clinic]:
    result = await db.execute(select(Clinic).order_by(Clinic.code))
    return list(result.scalars().all())


@router.get("/{clinic_id}", response_model=ClinicRead)
async def get_clinic(
    clinic_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Clinic:
    result = await db.execute(select(Clinic).where(Clinic.id == clinic_id))
    clinic = result.scalar_one_or_none()
    if clinic is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Clinic not found"
        )
    return clinic


@router.get("/{clinic_id}/metrics", response_model=List[MetricRead])
async def get_clinic_metrics(
    clinic_id: uuid.UUID,
    type: Optional[str] = Query(default=None, description="Metric type filter"),
    from_: Optional[datetime] = Query(default=None, alias="from"),
    to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=500, le=10000),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[Metric]:
    # Default window: last 24h
    if to is None:
        to = datetime.now(timezone.utc)
    if from_ is None:
        from_ = to - timedelta(hours=24)

    stmt = (
        select(Metric)
        .where(Metric.clinic_id == clinic_id)
        .where(Metric.time >= from_)
        .where(Metric.time <= to)
    )
    if type:
        stmt = stmt.where(Metric.metric_type == type)
    stmt = stmt.order_by(Metric.time.asc()).limit(limit)

    result = await db.execute(stmt)
    return list(result.scalars().all())
