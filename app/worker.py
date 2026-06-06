"""Production webhook-forwarding worker. Consumes the ASB queue; relies on
ASB max delivery count (set to 10 on the queue) + native DLQ for retries.
Run: python -m app.worker"""

import asyncio
import json

import structlog
from azure.servicebus.aio import ServiceBusClient

from app.features.webhooks.forward import forward_webhook
from app.shared.config import get_settings
from app.shared.database import get_session_factory
from app.shared.logging import configure_logging

log = structlog.get_logger()


async def main() -> None:
    configure_logging()
    settings = get_settings()
    session_factory = get_session_factory()
    client = ServiceBusClient.from_connection_string(
        settings.service_bus_connection_string
    )
    async with client:
        receiver = client.get_queue_receiver(queue_name=settings.service_bus_queue_name)
        async with receiver:
            log.info("worker_started", queue=settings.service_bus_queue_name)
            async for msg in receiver:
                try:
                    message = json.loads(str(msg))
                    async with session_factory() as session:
                        await forward_webhook(message, session)
                    await receiver.complete_message(msg)
                except Exception:
                    log.exception("worker_message_failed")
                    await receiver.abandon_message(msg)  # redeliver; DLQ after max deliveries


if __name__ == "__main__":
    asyncio.run(main())
