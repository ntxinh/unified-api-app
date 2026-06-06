import uuid

from fastapi import APIRouter, Depends

from app.features.connections.get_token.query import GetTokenQuery
from app.features.connections.get_token.schemas import TokenResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/connections/{connection_id}/token", response_model=TokenResponse)
async def get_token(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> TokenResponse:
    connection = await mediator.send(
        GetTokenQuery(connection_id=connection_id, current_app_id=current_app.id), deps
    )
    return TokenResponse(
        access_token=deps.crypto.decrypt(connection.access_token),
        refresh_token=(
            deps.crypto.decrypt(connection.refresh_token)
            if connection.refresh_token
            else None
        ),
        expires_at=connection.token_expires_at,
        provider=connection.provider,
        scope=connection.scope,
    )
