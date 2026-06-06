import json
from unittest.mock import AsyncMock, MagicMock, patch

from app.shared.messaging.servicebus import ServiceBusPublisher


async def test_publish_sends_json_message():
    with patch("app.shared.messaging.servicebus.ServiceBusClient") as client_cls:
        sender = AsyncMock()
        sender.__aenter__ = AsyncMock(return_value=sender)
        sender.__aexit__ = AsyncMock(return_value=False)
        client = MagicMock()
        client.get_queue_sender.return_value = sender
        client_cls.from_connection_string.return_value = client

        publisher = ServiceBusPublisher("Endpoint=sb://fake/", "webhook-events")
        await publisher.publish({"connection_id": "c1"})

        sender.send_messages.assert_awaited_once()
        sent = sender.send_messages.await_args.args[0]
        assert json.loads(str(sent)) == {"connection_id": "c1"}
