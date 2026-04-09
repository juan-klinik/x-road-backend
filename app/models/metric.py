"""Metric model — TimescaleDB hypertable for time-series data."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.clinic import Clinic


class MetricType(str, enum.Enum):
    SS_HEALTH = "ss_health"
    FHIR_PATIENT = "fhir_patient"
    FHIR_IPS = "fhir_ips"
    CPU = "cpu"
    MEMORY = "memory"
    DISK = "disk"
    CERT_AUTH_DAYS = "cert_auth_days"
    CERT_SIGN_DAYS = "cert_sign_days"
    GLOBAL_CONF_AGE_SECONDS = "global_conf_age_seconds"
    OPMON_REQUESTS = "opmon_requests"
    OPMON_ERRORS = "opmon_errors"
    RESPONSE_TIME_MS = "response_time_ms"


class Metric(Base):
    """Time-series metric.

    NOTE: TimescaleDB requires that the partitioning column (`time`) be part
    of any unique constraint. We declare a composite PK (time, clinic_id,
    metric_type) — duplicates are deduped at insert time by the service.
    """

    __tablename__ = "metrics"

    time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, nullable=False
    )
    clinic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("clinics.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    metric_type: Mapped[str] = mapped_column(
        String(64), primary_key=True, nullable=False
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    extra: Mapped[dict[str, Any]] = mapped_column(
        "extra", JSONB, nullable=False, default=dict
    )

    clinic: Mapped["Clinic"] = relationship(back_populates="metrics")

    __table_args__ = (
        Index("ix_metrics_clinic_type_time", "clinic_id", "metric_type", "time"),
    )
