"""Certificate Pydantic schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CertificateIn(BaseModel):
    cert_type: str  # "auth" | "sign"
    subject: str = ""
    issuer: str = ""
    not_before: datetime
    not_after: datetime
    fingerprint: str = ""


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    clinic_id: uuid.UUID
    cert_type: str
    subject: str
    issuer: str
    not_before: datetime
    not_after: datetime
    fingerprint: str
    last_checked_at: datetime
    days_until_expiry: int | None = None
    clinic_code: str | None = None
    clinic_name: str | None = None
