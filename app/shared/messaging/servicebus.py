import json

from azure.servicebus import ServiceBusMessage
from azure.servicebus.aio import ServiceBusClient


class ServiceBusPublisher:
    def __init__(self, connection_string: str, queue_name: str):
        self._client = ServiceBusClient.from_connection_string(connection_string)
        self._queue_name = queue_name

    async def publish(self, message: dict) -> None:
        sender = self._client.get_queue_sender(self._queue_name)
        async with sender:
            await sender.send_messages(ServiceBusMessage(json.dumps(message)))

    async def close(self) -> None:
        await self._client.close()
