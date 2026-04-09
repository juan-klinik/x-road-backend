"""Certificates listing — sorted by upcoming expiry."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.certificate import CertificateRead
from app.services.cert_monitor import list_certificates

router = APIRouter()


@router.get("", response_model=List[CertificateRead])
async def get_certificates(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[CertificateRead]:
    rows = await list_certificates(db)
    now = datetime.now(timezone.utc)
    out: List[CertificateRead] = []
    for cert, clinic in rows:
        days = (cert.not_after - now).days
        out.append(
            CertificateRead(
                id=cert.id,
                clinic_id=cert.clinic_id,
                cert_type=cert.cert_type,
                subject=cert.subject,
                issuer=cert.issuer,
                not_before=cert.not_before,
                not_after=cert.not_after,
                fingerprint=cert.fingerprint,
                last_checked_at=cert.last_checked_at,
                days_until_expiry=days,
                clinic_code=clinic.code,
                clinic_name=clinic.name,
            )
        )
    return out
