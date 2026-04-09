"""Async Redis client + JSON helpers."""
from __future__ import annotations

import json
from typing import Any, Optional

import redis.asyncio as redis

from app.config import settings

_redis_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.close()
        _redis_client = None


async def cache_get_json(key: str) -> Any | None:
    client = get_redis()
    try:
        raw = await client.get(key)
    except Exception:
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def cache_set_json(key: str, value: Any, ttl_seconds: int | None = None) -> None:
    client = get_redis()
    try:
        payload = json.dumps(value, default=str)
        if ttl_seconds:
            await client.set(key, payload, ex=ttl_seconds)
        else:
            await client.set(key, payload)
    except Exception:
        # Cache failures must not break requests
        pass


async def publish_event(channel: str, payload: dict[str, Any]) -> None:
    client = get_redis()
    try:
        await client.publish(channel, json.dumps(payload, default=str))
    except Exception:
        pass
