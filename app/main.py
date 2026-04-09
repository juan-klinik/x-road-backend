"""FastAPI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.redis import close_redis, get_redis

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", message="Starting xroad-monitor backend")
    # Touch redis to fail fast on misconfiguration (best-effort)
    try:
        await get_redis().ping()
        logger.info("redis_ready")
    except Exception as exc:  # noqa: BLE001
        logger.warning("redis_unreachable", error=str(exc))

    # Start the background scheduler (alert engine + cleanup + dashboard refresh)
    from app.tasks.scheduler import start_scheduler, stop_scheduler

    start_scheduler()

    try:
        yield
    finally:
        logger.info("shutdown")
        stop_scheduler()
        await close_redis()


app = FastAPI(
    title="X-Road Monitor API",
    version="0.1.0",
    description=(
        "Centralized monitoring API for X-Road Security Servers running at "
        "Mendoza clinics. Collects and serves only technical/operational "
        "metrics — never patient clinical data."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


# Routers (registered lazily to keep import order tidy)
from app.api.agent import router as agent_router  # noqa: E402
from app.api.v1.alerts import router as alerts_router  # noqa: E402
from app.api.v1.auth import router as auth_router  # noqa: E402
from app.api.v1.certificates import router as certificates_router  # noqa: E402
from app.api.v1.clinics import router as clinics_router  # noqa: E402
from app.api.v1.dashboard import router as dashboard_router  # noqa: E402
from app.api.v1.ws import router as ws_router  # noqa: E402

app.include_router(agent_router, prefix="/api/agent", tags=["agent"])
app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(dashboard_router, prefix="/api/v1", tags=["dashboard"])
app.include_router(clinics_router, prefix="/api/v1/clinics", tags=["clinics"])
app.include_router(alerts_router, prefix="/api/v1", tags=["alerts"])
app.include_router(certificates_router, prefix="/api/v1/certificates", tags=["certificates"])
app.include_router(ws_router, prefix="/api/v1/ws", tags=["websocket"])
