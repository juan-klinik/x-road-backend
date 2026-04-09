"""Application settings loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://xroad:xroad@db:5432/xroad_monitor"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"

    # JWT
    JWT_SECRET: str = "change-me-in-prod-please-32-bytes-minimum-string"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TTL_MINUTES: int = 60
    JWT_REFRESH_TTL_DAYS: int = 7

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # Scheduler / engine
    ALERT_ENGINE_INTERVAL_SECONDS: int = 30
    METRIC_RETENTION_DAYS: int = 90
    DASHBOARD_CACHE_TTL_SECONDS: int = 30
    DASHBOARD_REFRESH_INTERVAL_SECONDS: int = 15

    # Notifications (optional)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "alerts@klinik.dev"
    SLACK_WEBHOOK_URL: str = ""

    # Bootstrap admin
    ADMIN_EMAIL: str = "admin@klinik.dev"
    ADMIN_PASSWORD: str = "admin"

    # Logging
    LOG_LEVEL: str = "INFO"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
