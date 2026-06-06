import uuid
from dataclasses import dataclass

import structlog
from sqlalchemy import delete as sql_delete

from app.features.connections.get_token.query import load_owned_connection
from app.models import WebhookSubscription
from app.shared.mediator import Deps, handles

log = structlog.get_logger()


@dataclass
class DeleteConnectionCommand:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(DeleteConnectionCommand)
async def handle_delete_connection(cmd: DeleteConnectionCommand, deps: Deps) -> None:
    connection = await load_owned_connection(deps, cmd.connection_id, cmd.current_app_id)
    # Provider-side revocation is best-effort and provider-specific; HubSpot offers
    # DELETE /oauth/v1/refresh-tokens/{token} — added when the adapter grows a revoke().
    await deps.session.execute(
        sql_delete(WebhookSubscription).where(
            WebhookSubscription.connection_id == connection.id
        )
    )
    await deps.session.delete(connection)
    await deps.session.commit()
    log.info("connection_deleted", connection_id=str(cmd.connection_id))
