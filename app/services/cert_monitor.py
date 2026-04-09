"""Certificate ingestion service."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.certificate import Certificate
from app.models.clinic import Clinic
from app.schemas.certificate import CertificateIn


async def upsert_certificates(
    db: AsyncSession, clinic: Clinic, items: List[CertificateIn]
) -> int:
    """Replace the certificate set for a clinic.

    Strategy: for each (clinic_id, cert_type) pair in payload, delete the old
    row (if any) and insert a fresh one. Simple and avoids merge complexity.
    """
    if not items:
        return 0

    types_in_payload = {item.cert_type for item in items}
    if types_in_payload:
        await db.execute(
            delete(Certificate).where(
                Certificate.clinic_id == clinic.id,
                Certificate.cert_type.in_(types_in_payload),
            )
        )

    now = datetime.now(timezone.utc)
    for item in items:
        cert = Certificate(
            clinic_id=clinic.id,
            cert_type=item.cert_type,
            subject=item.subject,
            issuer=item.issuer,
            not_before=item.not_before,
            not_after=item.not_after,
            fingerprint=item.fingerprint,
            last_checked_at=now,
        )
        db.add(cert)

    await db.commit()
    return len(items)


async def list_certificates(db: AsyncSession) -> list[tuple[Certificate, Clinic]]:
    result = await db.execute(
        select(Certificate, Clinic)
        .join(Clinic, Certificate.clinic_id == Clinic.id)
        .order_by(Certificate.not_after.asc())
    )
    return list(result.all())
