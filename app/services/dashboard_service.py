"""Dashboard aggregator: builds the consolidated state of the 6 clinics."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.logging import get_logger
from app.core.redis import cache_get_json, cache_set_json
from app.database import AsyncSessionLocal
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.certificate import Certificate
from app.models.clinic import Clinic
from app.models.metric import Metric
from app.schemas.dashboard import (
    CertificateSummary,
    ClinicMetricSummary,
    DashboardClinic,
    DashboardResponse,
)

logger = get_logger(__name__)

DASHBOARD_CACHE_KEY = "dashboard:snapshot"
STALE_DATA_SECONDS = 300  # >5min => "gray" (no data)


def _compute_status(
    *,
    last_seen: Optional[datetime],
    metrics: Dict[str, ClinicMetricSummary],
    certificates: List[CertificateSummary],
    critical_alerts: int,
    warning_alerts: int,
) -> tuple[str, list[str]]:
    """Apply dashboard rules: red > yellow > green > gray."""
    issues: list[str] = []
    now = datetime.now(timezone.utc)

    if last_seen is None or (now - last_seen).total_seconds() > STALE_DATA_SECONDS:
        return "gray", ["No metrics in the last 5 minutes"]

    is_critical = False
    is_warning = False

    if critical_alerts > 0:
        is_critical = True
        issues.append(f"{critical_alerts} critical alert(s) active")

    if warning_alerts > 0:
        is_warning = True
        issues.append(f"{warning_alerts} warning alert(s) active")

    # ss_health: 1.0 = up, 0.0 = down
    ss = metrics.get("ss_health")
    if ss is not None and ss.value < 1.0:
        is_critical = True
        issues.append("Security Server down")

    # FHIR endpoints
    for fhir_type in ("fhir_patient", "fhir_ips"):
        m = metrics.get(fhir_type)
        if m is not None and m.value < 1.0:
            is_critical = True
            issues.append(f"FHIR endpoint {fhir_type} not responding")

    # Certificates
    for cert in certificates:
        if cert.days_until_expiry <= 7:
            is_critical = True
            issues.append(
                f"Certificate {cert.cert_type} expires in {cert.days_until_expiry}d"
            )
        elif cert.days_until_expiry <= 30:
            is_warning = True
            issues.append(
                f"Certificate {cert.cert_type} expires in {cert.days_until_expiry}d"
            )

    # Disk
    disk = metrics.get("disk")
    if disk is not None:
        if disk.value > 95:
            is_critical = True
            issues.append(f"Disk usage critical: {disk.value:.0f}%")
        elif disk.value > 85:
            is_warning = True
            issues.append(f"Disk usage high: {disk.value:.0f}%")

    # Error rate
    err = metrics.get("opmon_errors")
    if err is not None and err.value > 5:
        is_warning = True
        issues.append(f"Error rate {err.value:.1f}% above 5%")

    # Global config staleness
    gca = metrics.get("global_conf_age_seconds")
    if gca is not None and gca.value > 3600:
        is_critical = True
        issues.append("Global configuration stale (>1h)")

    if is_critical:
        return "red", issues
    if is_warning:
        return "yellow", issues
    return "green", issues or ["All systems operational"]


async def _build_uncached(db: AsyncSession) -> DashboardResponse:
    # 1. All clinics
    clinic_rows = (
        await db.execute(
            select(Clinic).where(Clinic.is_active.is_(True)).order_by(Clinic.code)
        )
    ).scalars().all()

    # 2. Latest metric per (clinic_id, metric_type) — TimescaleDB DISTINCT ON
    latest_rows = await db.execute(
        text(
            """
            SELECT DISTINCT ON (clinic_id, metric_type)
                clinic_id, metric_type, value, time, extra
            FROM metrics
            ORDER BY clinic_id, metric_type, time DESC
            """
        )
    )
    metrics_by_clinic: Dict[Any, Dict[str, ClinicMetricSummary]] = {}
    last_seen_by_clinic: Dict[Any, datetime] = {}
    for row in latest_rows:
        cid = row.clinic_id
        m = ClinicMetricSummary(
            metric_type=row.metric_type,
            value=float(row.value),
            time=row.time,
            metadata=row.extra or {},
        )
        metrics_by_clinic.setdefault(cid, {})[row.metric_type] = m
        if cid not in last_seen_by_clinic or row.time > last_seen_by_clinic[cid]:
            last_seen_by_clinic[cid] = row.time

    # 3. Active alert counts per clinic per severity
    alert_rows = await db.execute(
        select(
            Alert.clinic_id,
            Alert.severity,
            func.count(Alert.id),
        )
        .where(Alert.status == AlertStatus.ACTIVE.value)
        .group_by(Alert.clinic_id, Alert.severity)
    )
    alerts_by_clinic: Dict[Any, Dict[str, int]] = {}
    for clinic_id, severity, count in alert_rows:
        alerts_by_clinic.setdefault(clinic_id, {})[severity] = count

    # 4. Certificates per clinic
    cert_rows = (
        await db.execute(select(Certificate).order_by(Certificate.not_after.asc()))
    ).scalars().all()
    certs_by_clinic: Dict[Any, List[CertificateSummary]] = {}
    now = datetime.now(timezone.utc)
    for cert in cert_rows:
        days = (cert.not_after - now).days
        certs_by_clinic.setdefault(cert.clinic_id, []).append(
            CertificateSummary(
                cert_type=cert.cert_type,
                not_after=cert.not_after,
                days_until_expiry=days,
            )
        )

    # 5. Build per-clinic objects
    clinics: List[DashboardClinic] = []
    healthy = warning = critical = offline = 0
    total_active_alerts = 0

    for c in clinic_rows:
        metrics = metrics_by_clinic.get(c.id, {})
        certs = certs_by_clinic.get(c.id, [])
        sev_counts = alerts_by_clinic.get(c.id, {})
        critical_alerts = sev_counts.get(AlertSeverity.CRITICAL.value, 0)
        warning_alerts = sev_counts.get(AlertSeverity.WARNING.value, 0)
        info_alerts = sev_counts.get(AlertSeverity.INFO.value, 0)
        active_alerts = critical_alerts + warning_alerts + info_alerts
        total_active_alerts += active_alerts

        last_seen = last_seen_by_clinic.get(c.id)
        status_str, issues = _compute_status(
            last_seen=last_seen,
            metrics=metrics,
            certificates=certs,
            critical_alerts=critical_alerts,
            warning_alerts=warning_alerts,
        )

        if status_str == "red":
            critical += 1
        elif status_str == "yellow":
            warning += 1
        elif status_str == "green":
            healthy += 1
        else:
            offline += 1

        clinics.append(
            DashboardClinic(
                id=c.id,
                code=c.code,
                name=c.name,
                location=c.location,
                status=status_str,
                last_seen=last_seen,
                active_alerts=active_alerts,
                critical_alerts=critical_alerts,
                warning_alerts=warning_alerts,
                metrics=metrics,
                certificates=certs,
                issues=issues,
            )
        )

    return DashboardResponse(
        generated_at=datetime.now(timezone.utc),
        total_clinics=len(clinic_rows),
        healthy_clinics=healthy,
        warning_clinics=warning,
        critical_clinics=critical,
        offline_clinics=offline,
        total_active_alerts=total_active_alerts,
        clinics=clinics,
    )


async def build_dashboard(
    db: AsyncSession, *, force_refresh: bool = False
) -> DashboardResponse:
    if not force_refresh:
        cached = await cache_get_json(DASHBOARD_CACHE_KEY)
        if cached is not None:
            try:
                return DashboardResponse.model_validate(cached)
            except Exception:  # noqa: BLE001
                pass

    snapshot = await _build_uncached(db)

    await cache_set_json(
        DASHBOARD_CACHE_KEY,
        snapshot.model_dump(mode="json"),
        ttl_seconds=settings.DASHBOARD_CACHE_TTL_SECONDS,
    )
    return snapshot


async def refresh_dashboard_cache_job() -> None:
    """APScheduler job — proactively refresh the dashboard cache."""
    try:
        async with AsyncSessionLocal() as db:
            await build_dashboard(db, force_refresh=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("dashboard_refresh_failed", error=str(exc))
