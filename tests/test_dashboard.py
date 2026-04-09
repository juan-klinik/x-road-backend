"""Tests for the consolidated dashboard endpoint."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.metric import Metric

pytestmark = pytest.mark.asyncio


async def test_dashboard_requires_auth(client: AsyncClient):
    r = await client.get("/api/v1/dashboard")
    assert r.status_code == 401


async def test_dashboard_returns_clinics(
    client: AsyncClient, admin_token, clinic_with_key, db
):
    clinic, _ = clinic_with_key
    now = datetime.now(timezone.utc)
    rows = [
        {
            "time": now,
            "clinic_id": clinic.id,
            "metric_type": "ss_health",
            "value": 1.0,
            "extra": {},
        },
        {
            "time": now,
            "clinic_id": clinic.id,
            "metric_type": "cpu",
            "value": 35.0,
            "extra": {},
        },
    ]
    await db.execute(pg_insert(Metric).values(rows))
    await db.commit()

    r = await client.get(
        "/api/v1/dashboard?_=1",  # bypass any cache from a previous test
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_clinics"] == 1
    assert body["clinics"][0]["code"] == clinic.code


async def test_dashboard_marks_offline_when_stale(
    client: AsyncClient, admin_token, clinic_with_key, db
):
    """A clinic with no recent metrics should be 'gray'."""
    clinic, _ = clinic_with_key
    old_time = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.execute(
        pg_insert(Metric).values(
            [
                {
                    "time": old_time,
                    "clinic_id": clinic.id,
                    "metric_type": "ss_health",
                    "value": 1.0,
                    "extra": {},
                }
            ]
        )
    )
    await db.commit()

    # Force a fresh build (cache may have stale entries)
    from app.services.dashboard_service import build_dashboard

    snapshot = await build_dashboard(db, force_refresh=True)
    assert snapshot.offline_clinics == 1
    assert snapshot.clinics[0].status == "gray"
