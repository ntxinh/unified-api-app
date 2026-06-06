from app.shared.messaging.memory import InMemoryQueue


async def test_publish_then_get():
    queue = InMemoryQueue()
    await queue.publish({"connection_id": "c1", "payload": [1]})
    message = await queue.get()
    assert message == {"connection_id": "c1", "payload": [1]}
