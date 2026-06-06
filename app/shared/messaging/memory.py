import asyncio


class InMemoryQueue:
    """Local-dev/test queue. Single-process only — the consumer must run
    as a background task inside the same process (see app.main lifespan)."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[dict] = asyncio.Queue()

    async def publish(self, message: dict) -> None:
        await self._queue.put(message)

    async def get(self) -> dict:
        return await self._queue.get()
