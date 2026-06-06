import uuid
from dataclasses import dataclass

from sqlalchemy import select

from app.models import Connection, ExternalUser
from app.shared.mediator import Deps, handles


@dataclass
class ListConnectionsQuery:
    external_user_id: str
    current_app_id: uuid.UUID


@handles(ListConnectionsQuery)
async def handle_list_connections(
    query: ListConnectionsQuery, deps: Deps
) -> list[Connection]:
    rows = await deps.session.scalars(
        select(Connection)
        .join(ExternalUser, Connection.user_id == ExternalUser.id)
        .where(
            ExternalUser.external_id == query.external_user_id,
            Connection.app_id == query.current_app_id,
        )
    )
    return list(rows)
