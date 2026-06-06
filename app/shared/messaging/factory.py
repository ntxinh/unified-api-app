from app.shared.config import Settings
from app.shared.messaging.memory import InMemoryQueue
from app.shared.messaging.protocols import QueuePublisher

_memory_queue: InMemoryQueue | None = None


def get_memory_queue() -> InMemoryQueue:
    global _memory_queue
    if _memory_queue is None:
        _memory_queue = InMemoryQueue()
    return _memory_queue


def get_publisher(settings: Settings) -> QueuePublisher:
    if settings.queue_backend == "memory":
        return get_memory_queue()
    from app.shared.messaging.servicebus import ServiceBusPublisher  # Task 18

    return ServiceBusPublisher(
        settings.service_bus_connection_string, settings.service_bus_queue_name
    )
