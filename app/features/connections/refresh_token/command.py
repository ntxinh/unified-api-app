import uuid
from dataclasses import dataclass

import structlog
from fastapi import HTTPException

from app.features.connections.get_token.query import (
    load_owned_connection,
    refresh_connection_tokens,
)
from app.models import Connection
from app.shared.mediator import Deps, handles

log = structlog.get_logger()


@dataclass
class RefreshTokenCommand:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(RefreshTokenCommand)
async def handle_refresh_token(cmd: RefreshTokenCommand, deps: Deps) -> Connection:
    connection = await load_owned_connection(deps, cmd.connection_id, cmd.current_app_id)
    try:
        await refresh_connection_tokens(deps, connection)
        log.info("token_force_refreshed", connection_id=str(cmd.connection_id))
    except Exception as exc:
        log.warning(
            "token_force_refresh_failed", connection_id=str(cmd.connection_id), exc_info=True
        )
        await deps.session.rollback()
        raise HTTPException(status_code=502, detail="Provider refresh failed") from exc
    return connection
