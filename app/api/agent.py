"""Agent ingestion endpoints (X-Agent-Key authenticated)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_clinic_from_agent_key, get_db
from app.core.logging import get_logger
from app.core.redis import cache_set_json
from app.models.clinic import Clinic
from app.schemas.agent import (
    AckResponse,
    AgentCertificatesPayload,
    AgentMetricsPayload,
    HeartbeatPayload,
)
from app.services.cert_monitor import upsert_certificates
from app.services.metric_service import ingest_metrics

logger = get_logger(__name__)
router = APIRouter()

HEARTBEAT_TTL_SECONDS = 300


@router.post("/metrics", response_model=AckResponse)
async def post_metrics(
    payload: AgentMetricsPayload,
    clinic: Clinic = Depends(get_clinic_from_agent_key),
    db: AsyncSession = Depends(get_db),
) -> AckResponse:
    if payload.clinic_code and payload.clinic_code != clinic.code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="clinic_code does not match agent key",
        )

    received = await ingest_metrics(db, clinic, payload.metrics)
    return AckResponse(status="ok", received=received)


@router.post("/certificates", response_model=AckResponse)
async def post_certificates(
    payload: AgentCertificatesPayload,
    clinic: Clinic = Depends(get_clinic_from_agent_key),
    db: AsyncSession = Depends(get_db),
) -> AckResponse:
    if payload.clinic_code and payload.clinic_code != clinic.code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="clinic_code does not match agent key",
        )

    received = await upsert_certificates(db, clinic, payload.certificates)
    return AckResponse(status="ok", received=received)


@router.post("/heartbeat", response_model=AckResponse)
async def post_heartbeat(
    payload: HeartbeatPayload,
    clinic: Clinic = Depends(get_clinic_from_agent_key),
) -> AckResponse:
    ts = (payload.timestamp or datetime.now(timezone.utc)).isoformat()
    await cache_set_json(
        f"clinic:{clinic.code}:heartbeat",
        {"timestamp": ts, "agent_version": payload.agent_version},
        ttl_seconds=HEARTBEAT_TTL_SECONDS,
    )
    return AckResponse(status="ok", received=1)
