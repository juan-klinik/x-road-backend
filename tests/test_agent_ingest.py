"""Tests for the agent ingestion endpoints."""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.metric import Metric

pytestmark = pytest.mark.asyncio


async def test_post_metrics_ok(client: AsyncClient, clinic_with_key, db):
    clinic, api_key = clinic_with_key
    payload = {
        "clinic_code": clinic.code,
        "metrics": [
            {"metric_type": "cpu", "value": 42.5, "metadata": {"host": "ss1"}},
            {"metric_type": "memory", "value": 71.0},
            {"metric_type": "ss_health", "value": 1.0},
        ],
    }
    r = await client.post(
        "/api/agent/metrics",
        headers={"X-Agent-Key": api_key},
        json=payload,
    )
    assert r.status_code == 200, r.text
    assert r.json()["received"] == 3

    rows = (
        await db.execute(select(Metric).where(Metric.clinic_id == clinic.id))
    ).scalars().all()
    assert len(rows) == 3


async def test_post_metrics_bad_key(client: AsyncClient, clinic_with_key):
    clinic, _api_key = clinic_with_key
    r = await client.post(
        "/api/agent/metrics",
        headers={"X-Agent-Key": "not-a-real-key"},
        json={"clinic_code": clinic.code, "metrics": []},
    )
    assert r.status_code == 401


async def test_post_metrics_missing_key(client: AsyncClient):
    r = await client.post("/api/agent/metrics", json={"metrics": []})
    assert r.status_code == 401


async def test_post_certificates(client: AsyncClient, clinic_with_key, db):
    from datetime import datetime, timedelta, timezone

    from app.models.certificate import Certificate

    clinic, api_key = clinic_with_key
    now = datetime.now(timezone.utc).isoformat()
    later = (datetime.now(timezone.utc) + timedelta(days=180)).isoformat()
    r = await client.post(
        "/api/agent/certificates",
        headers={"X-Agent-Key": api_key},
        json={
            "clinic_code": clinic.code,
            "certificates": [
                {
                    "cert_type": "auth",
                    "subject": "CN=test",
                    "issuer": "CN=CA",
                    "not_before": now,
                    "not_after": later,
                    "fingerprint": "abc",
                }
            ],
        },
    )
    assert r.status_code == 200
    rows = (
        await db.execute(select(Certificate).where(Certificate.clinic_id == clinic.id))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].cert_type == "auth"


async def test_heartbeat(client: AsyncClient, clinic_with_key):
    clinic, api_key = clinic_with_key
    r = await client.post(
        "/api/agent/heartbeat",
        headers={"X-Agent-Key": api_key},
        json={"clinic_code": clinic.code, "agent_version": "0.1.0"},
    )
    assert r.status_code == 200
