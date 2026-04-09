"""Metric Pydantic schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MetricIn(BaseModel):
    metric_type: str
    value: float
    timestamp: Optional[datetime] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MetricBatch(BaseModel):
    clinic_code: Optional[str] = None
    metrics: List[MetricIn] = Field(default_factory=list)


class MetricRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    time: datetime
    clinic_id: uuid.UUID
    metric_type: str
    value: float
    extra: dict[str, Any] = Field(default_factory=dict)
