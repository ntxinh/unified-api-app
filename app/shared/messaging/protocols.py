from typing import Protocol


class QueuePublisher(Protocol):
    async def publish(self, message: dict) -> None: ...
