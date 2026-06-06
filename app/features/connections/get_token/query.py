import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from fastapi import HTTPException

from app.models import App, Connection
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider

log = structlog.get_logger()

REFRESH_WINDOW = timedelta(minutes=5)


@dataclass
class GetTokenQuery:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


async def load_owned_connection(
    deps: Deps, connection_id: uuid.UUID, current_app_id: uuid.UUID
) -> Connection:
    connection = await deps.session.get(Connection, connection_id)
    if connection is None or connection.app_id != current_app_id:
        raise HTTPException(status_code=404, detail="Connection not found")
    return connection


async def refresh_connection_tokens(deps: Deps, connection: Connection) -> None:
    """Refresh via provider and persist re-encrypted tokens. Raises on provider error."""
    app = await deps.session.get(App, connection.app_id)
    provider = get_provider(connection.provider)
    result = await provider.refresh(
        client_id=deps.crypto.decrypt(app.client_id),
        client_secret=deps.crypto.decrypt(app.client_secret),
        refresh_token=deps.crypto.decrypt(connection.refresh_token),
    )
    connection.access_token = deps.crypto.encrypt(result.access_token)
    if result.refresh_token:
        connection.refresh_token = deps.crypto.encrypt(result.refresh_token)
    connection.token_expires_at = result.expires_at
    await deps.session.commit()


def _needs_refresh(connection: Connection) -> bool:
    if connection.refresh_token is None or connection.token_expires_at is None:
        return False
    expires_at = connection.token_expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC) + REFRESH_WINDOW


@handles(GetTokenQuery)
async def handle_get_token(query: GetTokenQuery, deps: Deps) -> Connection:
    connection = await load_owned_connection(deps, query.connection_id, query.current_app_id)
    if _needs_refresh(connection):
        try:
            await refresh_connection_tokens(deps, connection)
        except Exception:
            log.warning("token_refresh_failed", connection_id=str(connection.id), exc_info=True)
            await deps.session.rollback()
    return connection
