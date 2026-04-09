"""WebSocket endpoint for real-time dashboard events.

Authenticates with a JWT passed as `?token=...` (browsers can't set custom
headers on WebSocket handshakes). Subscribes to the Redis 'events' channel
and forwards each message to the connected client.
"""
from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.security import decode_token

logger = get_logger(__name__)
router = APIRouter()

EVENT_CHANNEL = "events"


@router.websocket("/dashboard")
async def dashboard_ws(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
) -> None:
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    payload = decode_token(token)
    if payload is None or payload.get("type") != "access":
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    logger.info("ws_connected", subject=payload.get("sub"))

    redis = get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(EVENT_CHANNEL)

    async def reader_task() -> None:
        async for message in pubsub.listen():
            if message is None or message.get("type") != "message":
                continue
            data = message.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            try:
                await websocket.send_text(data)
            except Exception:
                break

    reader = asyncio.create_task(reader_task())

    try:
        while True:
            # Drain any incoming pings/messages from client
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                # Send a keepalive
                try:
                    await websocket.send_text(json.dumps({"type": "ping"}))
                except Exception:
                    break
            except WebSocketDisconnect:
                break
    finally:
        reader.cancel()
        try:
            await pubsub.unsubscribe(EVENT_CHANNEL)
            await pubsub.close()
        except Exception:
            pass
        logger.info("ws_disconnected")
