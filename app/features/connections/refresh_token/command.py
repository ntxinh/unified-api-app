import uuid
from dataclasses import dataclass

from app.features.connections.get_token.query import (
    load_owned_connection,
    refresh_connection_tokens,
)
from app.models import Connection
from app.shared.mediator import Deps, handles


@dataclass
class RefreshTokenCommand:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(RefreshTokenCommand)
async def handle_refresh_token(cmd: RefreshTokenCommand, deps: Deps) -> Connection:
    connection = await load_owned_connection(deps, cmd.connection_id, cmd.current_app_id)
    await refresh_connection_tokens(deps, connection)
    return connection
