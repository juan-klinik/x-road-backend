"""Clinic model — registered Security Server tenants."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.alert import Alert
    from app.models.certificate import Certificate
    from app.models.metric import Metric


class Clinic(Base):
    __tablename__ = "clinics"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    location: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    security_server_host: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    xroad_member_code: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    xroad_subsystem: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    agent_api_key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    alerts: Mapped[List["Alert"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
    certificates: Mapped[List["Certificate"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
    metrics: Mapped[List["Metric"]] = relationship(
        back_populates="clinic", cascade="all, delete-orphan"
    )
