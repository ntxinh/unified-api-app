"""Production webhook-forwarding worker. Consumes the ASB queue; relies on
ASB max delivery count (set to 10 on the queue) + native DLQ for retries.
Run: python -m app.worker"""

import asyncio
import json
import signal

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

    loop = asyncio.get_running_loop()
    current_task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, lambda: current_task.cancel())

    log.info("worker_starting", queue=settings.service_bus_queue_name)
    client = ServiceBusClient.from_connection_string(
        settings.service_bus_connection_string
    )
    try:
        async with client:
            receiver = client.get_queue_receiver(queue_name=settings.service_bus_queue_name)
            async with receiver:
                log.info("worker_started", queue=settings.service_bus_queue_name)
                async for msg in receiver:
                    try:
                        message = json.loads(b"".join(msg.body).decode())
                        async with session_factory() as session:
                            await forward_webhook(message, session)
                        await receiver.complete_message(msg)
                    except asyncio.CancelledError:
                        await receiver.abandon_message(msg)
                        raise
                    except Exception:
                        log.exception("worker_message_failed")
                        await receiver.abandon_message(msg)  # redeliver; DLQ after max deliveries
    except asyncio.CancelledError:
        log.info("worker_shutdown")


if __name__ == "__main__":
    asyncio.run(main())
