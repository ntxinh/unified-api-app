import uuid

from fastapi import APIRouter, Depends

from app.features.connections.delete_connection.command import DeleteConnectionCommand
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> None:
    await mediator.send(
        DeleteConnectionCommand(
            connection_id=connection_id, current_app_id=current_app.id
        ),
        deps,
    )
