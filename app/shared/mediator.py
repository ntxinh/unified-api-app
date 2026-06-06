"""In-house mediator. CQRS by naming convention: *Command mutates, *Query reads.
Handlers are async functions (message, deps: Deps) -> result, registered with @handles."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import Settings
from app.shared.encryption import TokenEncryption
from app.shared.messaging.protocols import QueuePublisher


@dataclass
class Deps:
    session: AsyncSession
    settings: Settings
    crypto: TokenEncryption
    publisher: QueuePublisher


Handler = Callable[[Any, Deps], Awaitable[Any]]

_handlers: dict[type, Handler] = {}


def handles(message_type: type) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        _handlers[message_type] = fn
        return fn

    return decorator


async def send(message: Any, deps: Deps) -> Any:
    handler = _handlers.get(type(message))
    if handler is None:
        raise LookupError(f"No handler registered for {type(message).__name__}")
    return await handler(message, deps)
