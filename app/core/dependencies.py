"""FastAPI dependency providers (DB, current user, agent auth)."""
from __future__ import annotations

from typing import AsyncIterator, Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token, verify_api_key
from app.database import AsyncSessionLocal
from app.models.clinic import Clinic
from app.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token"
        )

    payload = decode_token(token)
    if payload is None or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        )

    email = payload.get("sub")
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject"
        )

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
        )
    return user


def require_role(*allowed_roles: str):
    async def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return _checker


require_admin = require_role(UserRole.ADMIN.value)


async def get_clinic_from_agent_key(
    x_agent_key: Optional[str] = Header(default=None, alias="X-Agent-Key"),
    db: AsyncSession = Depends(get_db),
) -> Clinic:
    if not x_agent_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Agent-Key header",
        )

    # We need to scan active clinics and verify the bcrypt hash. With only 6
    # clinics this is fine. For larger fleets you'd add a non-secret key id
    # prefix and look it up directly.
    result = await db.execute(select(Clinic).where(Clinic.is_active.is_(True)))
    clinics = result.scalars().all()
    for clinic in clinics:
        if verify_api_key(x_agent_key, clinic.agent_api_key_hash):
            return clinic

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent API key"
    )
