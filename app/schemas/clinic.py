"""Clinic Pydantic schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ClinicBase(BaseModel):
    name: str
    code: str
    location: str = ""
    security_server_host: str = ""
    xroad_member_code: str = ""
    xroad_subsystem: str = ""


class ClinicCreate(ClinicBase):
    pass


class ClinicRead(ClinicBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
