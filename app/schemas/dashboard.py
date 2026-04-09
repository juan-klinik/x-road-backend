"""Dashboard consolidated response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

ClinicStatus = Literal["green", "yellow", "red", "gray"]


class ClinicMetricSummary(BaseModel):
    metric_type: str
    value: float
    time: datetime
    metadata: Dict[str, Any] = Field(default_factory=dict)


class CertificateSummary(BaseModel):
    cert_type: str
    not_after: datetime
    days_until_expiry: int


class DashboardClinic(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    location: str
    status: ClinicStatus
    last_seen: Optional[datetime] = None
    active_alerts: int = 0
    critical_alerts: int = 0
    warning_alerts: int = 0
    metrics: Dict[str, ClinicMetricSummary] = Field(default_factory=dict)
    certificates: List[CertificateSummary] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)


class DashboardResponse(BaseModel):
    generated_at: datetime
    total_clinics: int
    healthy_clinics: int
    warning_clinics: int
    critical_clinics: int
    offline_clinics: int
    total_active_alerts: int
    clinics: List[DashboardClinic]
