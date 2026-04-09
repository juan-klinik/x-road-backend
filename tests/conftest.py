"""Pytest fixtures.

Each test gets a clean schema; we use the same TimescaleDB instance from
docker-compose. The fixtures clean up tables (not the schema) between tests
to keep things fast and avoid Alembic round trips.
"""
from __future__ import annotations

import os
from typing import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, text

# Force the test database to a separate Redis db to avoid clobbering dev cache
os.environ.setdefault("REDIS_URL", "redis://redis:6379/15")

from app.core.redis import get_redis  # noqa: E402
from app.core.security import generate_api_key, hash_api_key, hash_password  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.alert import Alert  # noqa: E402
from app.models.alert_rule import AlertRule  # noqa: E402
from app.models.certificate import Certificate  # noqa: E402
from app.models.clinic import Clinic  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def _clean_state():
    """Wipe DB rows AND Redis cache between tests (keeps the schema intact)."""
    async with AsyncSessionLocal() as db:
        await db.execute(text("TRUNCATE TABLE metrics"))
        await db.execute(delete(Alert))
        await db.execute(delete(Certificate))
        await db.execute(delete(AlertRule))
        await db.execute(delete(Clinic))
        await db.execute(delete(User))
        await db.commit()
    try:
        await get_redis().flushdb()
    except Exception:
        pass
    yield


@pytest_asyncio.fixture
async def db():
    async with AsyncSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_user(db) -> User:
    user = User(
        email="admin@test.local",
        password_hash=hash_password("admin1234"),
        full_name="Test Admin",
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest_asyncio.fixture
async def viewer_user(db) -> User:
    user = User(
        email="viewer@test.local",
        password_hash=hash_password("viewer1234"),
        full_name="Test Viewer",
        role=UserRole.VIEWER.value,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest_asyncio.fixture
async def admin_token(client: AsyncClient, admin_user: User) -> str:
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.local", "password": "admin1234"},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest_asyncio.fixture
async def viewer_token(client: AsyncClient, viewer_user: User) -> str:
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@test.local", "password": "viewer1234"},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest_asyncio.fixture
async def clinic_with_key(db) -> tuple[Clinic, str]:
    api_key = generate_api_key()
    clinic = Clinic(
        name="Test Clinic",
        code="testclinic",
        location="Test City",
        security_server_host="ss.test.local",
        xroad_member_code="MZA-TEST",
        xroad_subsystem="hsi-fhir",
        agent_api_key_hash=hash_api_key(api_key),
        is_active=True,
    )
    db.add(clinic)
    await db.commit()
    await db.refresh(clinic)
    return clinic, api_key
