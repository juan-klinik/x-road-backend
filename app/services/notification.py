"""Notification dispatchers — email, Slack, generic webhook.

All transports are best-effort: failures are logged but never raised, so a
broken webhook can't bring down the alert engine.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Iterable

import httpx

from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


async def send_email(subject: str, body: str, recipients: Iterable[str]) -> bool:
    if not settings.SMTP_HOST:
        logger.debug("smtp_disabled")
        return False
    try:
        msg = EmailMessage()
        msg["From"] = settings.SMTP_FROM
        msg["To"] = ", ".join(recipients)
        msg["Subject"] = subject
        msg.set_content(body)

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("smtp_send_failed", error=str(exc))
        return False


async def send_slack_webhook(text: str) -> bool:
    if not settings.SLACK_WEBHOOK_URL:
        logger.debug("slack_disabled")
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                settings.SLACK_WEBHOOK_URL, json={"text": text}
            )
        return r.status_code < 400
    except Exception as exc:  # noqa: BLE001
        logger.warning("slack_send_failed", error=str(exc))
        return False


async def send_generic_webhook(url: str, payload: dict) -> bool:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json=payload)
        return r.status_code < 400
    except Exception as exc:  # noqa: BLE001
        logger.warning("webhook_send_failed", url=url, error=str(exc))
        return False


async def dispatch_alert(
    *, channels: list[str], severity: str, title: str, body: str
) -> list[str]:
    """Send to all configured channels. Returns the list of channels that
    actually delivered (or attempted to deliver in stub mode)."""
    delivered: list[str] = []
    for channel in channels:
        if channel == "email":
            ok = await send_email(
                subject=f"[{severity.upper()}] {title}",
                body=body,
                recipients=[settings.ADMIN_EMAIL],
            )
            if ok:
                delivered.append("email")
        elif channel == "slack":
            ok = await send_slack_webhook(f"*[{severity.upper()}]* {title}\n{body}")
            if ok:
                delivered.append("slack")
        else:
            logger.debug("unknown_channel", channel=channel)
    return delivered
