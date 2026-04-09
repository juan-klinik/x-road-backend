"""Alert + AlertRule Pydantic schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    clinic_id: uuid.UUID
    rule_id: uuid.UUID
    severity: str
    status: str
    message: str
    triggered_at: datetime
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    notified_channels: List[str] = Field(default_factory=list)


class AlertPatch(BaseModel):
    status: str  # "acknowledged" or "resolved"


class AlertRuleBase(BaseModel):
    name: str
    metric_type: str
    condition: str
    threshold: float = 0.0
    duration_seconds: int = 0
    severity: str
    channels: List[str] = Field(default_factory=list)
    is_active: bool = True


class AlertRuleCreate(AlertRuleBase):
    pass


class AlertRuleRead(AlertRuleBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
