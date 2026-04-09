"""Seed script — populates the database with realistic dev data.

Usage (inside docker container):

    docker compose exec api python -m scripts.seed

It will:
  - create the 6 Mendoza clinics
  - generate (and PRINT, in cleartext, ONCE) an API key per clinic
  - create the admin user
  - insert the predefined alert rules
  - insert 24h of simulated metrics
  - insert sample certificates with varied expiry dates
"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.core.security import generate_api_key, hash_api_key, hash_password
from app.database import AsyncSessionLocal
from app.models.alert_rule import AlertCondition, AlertRule
from app.models.certificate import Certificate, CertificateType
from app.models.clinic import Clinic
from app.models.metric import Metric, MetricType
from app.models.user import User, UserRole

CLINICS = [
    ("ateneo", "Clínica Ateneo", "Av. Mitre 100, Mendoza Capital"),
    ("alvear", "Clínica Alvear", "Av. Alvear 200, Mendoza Capital"),
    ("sanrafael", "Clínica San Rafael", "Av. España 100, San Rafael"),
    ("godoycruz", "Clínica Godoy Cruz", "Hipólito Yrigoyen 800, Godoy Cruz"),
    ("maipu", "Clínica Maipú", "Av. San Martín 50, Maipú"),
    ("lujan", "Clínica Luján de Cuyo", "Roque Sáenz Peña 1500, Luján de Cuyo"),
]

ALERT_RULES = [
    {
        "name": "ss_down",
        "metric_type": MetricType.SS_HEALTH.value,
        "condition": AlertCondition.ABSENT.value,
        "threshold": 0.0,
        "duration_seconds": 120,
        "severity": "critical",
        "channels": ["email", "slack"],
    },
    {
        "name": "cert_auth_expiring",
        "metric_type": MetricType.CERT_AUTH_DAYS.value,
        "condition": AlertCondition.LT.value,
        "threshold": 30,
        "duration_seconds": 0,
        "severity": "warning",
        "channels": ["email"],
    },
    {
        "name": "cert_auth_critical",
        "metric_type": MetricType.CERT_AUTH_DAYS.value,
        "condition": AlertCondition.LT.value,
        "threshold": 7,
        "duration_seconds": 0,
        "severity": "critical",
        "channels": ["email", "slack"],
    },
    {
        "name": "global_conf_stale",
        "metric_type": MetricType.GLOBAL_CONF_AGE_SECONDS.value,
        "condition": AlertCondition.GT.value,
        "threshold": 3600,
        "duration_seconds": 0,
        "severity": "critical",
        "channels": ["email", "slack"],
    },
    {
        "name": "fhir_patient_down",
        "metric_type": MetricType.FHIR_PATIENT.value,
        "condition": AlertCondition.ABSENT.value,
        "threshold": 0,
        "duration_seconds": 300,
        "severity": "critical",
        "channels": ["email", "slack"],
    },
    {
        "name": "high_error_rate",
        "metric_type": MetricType.OPMON_ERRORS.value,
        "condition": AlertCondition.GT.value,
        "threshold": 5,
        "duration_seconds": 0,
        "severity": "warning",
        "channels": ["slack"],
    },
    {
        "name": "disk_full",
        "metric_type": MetricType.DISK.value,
        "condition": AlertCondition.GT.value,
        "threshold": 85,
        "duration_seconds": 0,
        "severity": "warning",
        "channels": ["email"],
    },
]


async def seed_clinics(db) -> dict[str, str]:
    """Returns a dict of {code: cleartext_api_key} for the operator."""
    keys: dict[str, str] = {}
    for code, name, location in CLINICS:
        existing = (
            await db.execute(select(Clinic).where(Clinic.code == code))
        ).scalar_one_or_none()
        if existing:
            print(f"  - clinic {code} already exists, leaving key untouched")
            continue
        api_key = generate_api_key()
        clinic = Clinic(
            name=name,
            code=code,
            location=location,
            security_server_host=f"ss.{code}.local",
            xroad_member_code=f"MZA-{code.upper()}",
            xroad_subsystem="hsi-fhir",
            agent_api_key_hash=hash_api_key(api_key),
            is_active=True,
        )
        db.add(clinic)
        keys[code] = api_key
    await db.commit()
    return keys


async def seed_admin(db) -> None:
    existing = (
        await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))
    ).scalar_one_or_none()
    if existing:
        print(f"  - admin user {settings.ADMIN_EMAIL} already exists")
        return
    db.add(
        User(
            email=settings.ADMIN_EMAIL,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            full_name="Platform Administrator",
            role=UserRole.ADMIN.value,
            is_active=True,
        )
    )
    await db.commit()
    print(
        f"  - admin user created: {settings.ADMIN_EMAIL} / {settings.ADMIN_PASSWORD}"
    )


async def seed_rules(db) -> None:
    for rule_data in ALERT_RULES:
        existing = (
            await db.execute(
                select(AlertRule).where(AlertRule.name == rule_data["name"])
            )
        ).scalar_one_or_none()
        if existing:
            continue
        db.add(AlertRule(**rule_data, is_active=True))
    await db.commit()


async def seed_metrics(db) -> None:
    """Insert ~24h of metrics, one sample every 5 min, for every clinic."""
    clinics = (await db.execute(select(Clinic))).scalars().all()
    if not clinics:
        return

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    points = 24 * 12  # 5-min samples
    rows: list[dict] = []

    for clinic in clinics:
        # Each clinic gets a slightly different baseline
        cpu_base = random.uniform(15, 35)
        mem_base = random.uniform(40, 60)
        disk_base = random.uniform(30, 75)
        rt_base = random.uniform(80, 250)

        for i in range(points):
            ts = now - timedelta(minutes=5 * (points - i))
            rows.extend(
                [
                    _row(ts, clinic.id, MetricType.CPU.value,
                         max(0, min(100, cpu_base + random.gauss(0, 6)))),
                    _row(ts, clinic.id, MetricType.MEMORY.value,
                         max(0, min(100, mem_base + random.gauss(0, 4)))),
                    _row(ts, clinic.id, MetricType.DISK.value,
                         max(0, min(100, disk_base + i * 0.005))),
                    _row(ts, clinic.id, MetricType.RESPONSE_TIME_MS.value,
                         max(10, rt_base + random.gauss(0, 30))),
                    _row(ts, clinic.id, MetricType.SS_HEALTH.value, 1.0),
                    _row(ts, clinic.id, MetricType.FHIR_PATIENT.value,
                         1.0 if random.random() > 0.02 else 0.0),
                    _row(ts, clinic.id, MetricType.FHIR_IPS.value,
                         1.0 if random.random() > 0.02 else 0.0),
                    _row(ts, clinic.id, MetricType.OPMON_REQUESTS.value,
                         random.uniform(20, 80)),
                    _row(ts, clinic.id, MetricType.OPMON_ERRORS.value,
                         random.uniform(0, 4)),
                    _row(ts, clinic.id, MetricType.GLOBAL_CONF_AGE_SECONDS.value,
                         random.uniform(60, 1500)),
                ]
            )

    # bulk upsert in chunks
    CHUNK = 1000
    for start in range(0, len(rows), CHUNK):
        chunk = rows[start:start + CHUNK]
        stmt = pg_insert(Metric).values(chunk)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["time", "clinic_id", "metric_type"]
        )
        await db.execute(stmt)
    await db.commit()
    print(f"  - inserted {len(rows)} metric points (~24h, all clinics)")


def _row(ts, clinic_id, metric_type, value):
    return {
        "time": ts,
        "clinic_id": clinic_id,
        "metric_type": metric_type,
        "value": float(value),
        "extra": {},
    }


async def seed_certificates(db) -> None:
    clinics = (await db.execute(select(Clinic))).scalars().all()
    if not clinics:
        return

    # Wipe and re-insert
    await db.execute(delete(Certificate))

    now = datetime.now(timezone.utc)
    # Vary expiry per clinic to test all dashboard states
    expiries = [400, 200, 25, 5, 90, 365]  # days from now

    for clinic, exp_days in zip(clinics, expiries):
        for cert_type in (CertificateType.AUTH.value, CertificateType.SIGN.value):
            db.add(
                Certificate(
                    clinic_id=clinic.id,
                    cert_type=cert_type,
                    subject=f"CN={clinic.code}, OU=HSI, O=Mendoza",
                    issuer="CN=EDI Mendoza CA",
                    not_before=now - timedelta(days=365),
                    not_after=now + timedelta(days=exp_days),
                    fingerprint=f"sha256:{clinic.code}-{cert_type}",
                    last_checked_at=now,
                )
            )
    await db.commit()
    print(f"  - inserted certificates for {len(clinics)} clinics")


async def main() -> None:
    print("Seeding xroad-monitor database...")
    async with AsyncSessionLocal() as db:
        print("- clinics")
        keys = await seed_clinics(db)
        print("- admin user")
        await seed_admin(db)
        print("- alert rules")
        await seed_rules(db)
        print("- metrics (this may take a few seconds)")
        await seed_metrics(db)
        print("- certificates")
        await seed_certificates(db)

    if keys:
        print("\n=== AGENT API KEYS (save these — shown ONCE) ===")
        for code, key in keys.items():
            print(f"  {code:12s} {key}")
        print("================================================\n")

    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
