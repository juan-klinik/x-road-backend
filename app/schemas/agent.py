"""Agent ingestion payload schemas."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.certificate import CertificateIn
from app.schemas.metric import MetricIn


class AgentMetricsPayload(BaseModel):
    clinic_code: Optional[str] = None
    agent_version: Optional[str] = None
    metrics: List[MetricIn] = Field(default_factory=list)


class AgentCertificatesPayload(BaseModel):
    clinic_code: Optional[str] = None
    certificates: List[CertificateIn] = Field(default_factory=list)


class HeartbeatPayload(BaseModel):
    clinic_code: Optional[str] = None
    agent_version: Optional[str] = None
    timestamp: Optional[datetime] = None


class AckResponse(BaseModel):
    status: str = "ok"
    received: int = 0
