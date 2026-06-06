import asyncio
import uuid

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import App, Connection
from app.shared.messaging.memory import InMemoryQueue

log = structlog.get_logger()


async def forward_webhook(message: dict, session: AsyncSession) -> None:
    """POST the relayed event to the owning app's webhook_url. Raises on failure
    so the queue layer retries (ASB abandon/redeliver; memory consumer logs)."""
    connection = await session.get(Connection, uuid.UUID(message["connection_id"]))
    if connection is None:
        log.warning(
            "forward_skipped_missing_connection", connection_id=message.get("connection_id")
        )
        return
    app = await session.get(App, connection.app_id)
    if app is None or not app.webhook_url:
        log.warning("forward_skipped_no_webhook_url", connection_id=message["connection_id"])
        return
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            app.webhook_url,
            json={
                "connection_id": message["connection_id"],
                "provider": message["provider"],
                "payload": message["payload"],
                "received_at": message["received_at"],
            },
        )
        resp.raise_for_status()
    log.info("webhook_forwarded", connection_id=message["connection_id"])


async def run_memory_consumer(queue: InMemoryQueue, session_factory) -> None:
    """Local-dev consumer: drains the in-memory queue inside the API process.
    No redelivery/DLQ semantics — production uses the ASB worker (app/worker.py)."""
    while True:
        message = await queue.get()
        try:
            async with session_factory() as session:
                await forward_webhook(message, session)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("webhook_forward_failed", connection_id=message.get("connection_id"))
