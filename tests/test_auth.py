"""Tests for /api/v1/auth/*."""
from __future__ import annotations

import pytest
from httpx import AsyncClient


pytestmark = pytest.mark.asyncio


async def test_login_ok(client: AsyncClient, admin_user):
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.local", "password": "admin1234"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]


async def test_login_bad_password(client: AsyncClient, admin_user):
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.local", "password": "wrong"},
    )
    assert r.status_code == 401


async def test_me_returns_user(client: AsyncClient, admin_token):
    r = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    assert r.json()["email"] == "admin@test.local"
    assert r.json()["role"] == "admin"


async def test_viewer_cannot_create_alert_rule(
    client: AsyncClient, viewer_token
):
    r = await client.post(
        "/api/v1/alerts/rules",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={
            "name": "should_fail",
            "metric_type": "cpu",
            "condition": "gt",
            "threshold": 90,
            "duration_seconds": 60,
            "severity": "warning",
            "channels": [],
        },
    )
    assert r.status_code == 403


async def test_admin_can_create_alert_rule(
    client: AsyncClient, admin_token
):
    r = await client.post(
        "/api/v1/alerts/rules",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "cpu_test_rule",
            "metric_type": "cpu",
            "condition": "gt",
            "threshold": 95,
            "duration_seconds": 0,
            "severity": "warning",
            "channels": [],
        },
    )
    assert r.status_code == 201
    assert r.json()["name"] == "cpu_test_rule"
