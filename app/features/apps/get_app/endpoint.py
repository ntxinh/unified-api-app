import uuid

from fastapi import APIRouter, Depends

from app.features.apps.get_app.query import GetAppQuery
from app.features.apps.get_app.schemas import AppDetailsResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/apps/{app_id}", response_model=AppDetailsResponse)
async def get_app(
    app_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> AppDetailsResponse:
    app = await mediator.send(GetAppQuery(app_id=app_id, current_app_id=current_app.id), deps)
    return AppDetailsResponse(
        app_id=app.id,
        name=app.name,
        provider=app.provider,
        scopes=app.scopes,
        redirect_uri=app.redirect_uri,
        webhook_url=app.webhook_url,
        allowed_origins=app.allowed_origins,
        is_active=app.is_active,
    )
