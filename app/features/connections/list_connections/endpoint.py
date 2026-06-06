from fastapi import APIRouter, Depends

from app.features.connections.list_connections.query import ListConnectionsQuery
from app.features.connections.list_connections.schemas import (
    ConnectionListResponse,
    ConnectionSummary,
)
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get(
    "/external_users/{external_user_id}/connections",
    response_model=ConnectionListResponse,
)
async def list_connections(
    external_user_id: str,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> ConnectionListResponse:
    connections = await mediator.send(
        ListConnectionsQuery(
            external_user_id=external_user_id, current_app_id=current_app.id
        ),
        deps,
    )
    return ConnectionListResponse(
        connections=[
            ConnectionSummary(
                connection_id=c.id,
                provider=c.provider,
                scope=c.scope,
                token_expires_at=c.token_expires_at,
                created_at=c.created_at,
            )
            for c in connections
        ]
    )
