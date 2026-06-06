import uuid

from fastapi import APIRouter, Depends

from app.features.connections.get_token.schemas import TokenResponse
from app.features.connections.refresh_token.command import RefreshTokenCommand
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.post("/connections/{connection_id}/refresh", response_model=TokenResponse)
async def refresh_token(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> TokenResponse:
    connection = await mediator.send(
        RefreshTokenCommand(connection_id=connection_id, current_app_id=current_app.id),
        deps,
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
