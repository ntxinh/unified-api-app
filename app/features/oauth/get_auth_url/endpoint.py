import uuid

from fastapi import APIRouter, Depends

from app.features.oauth.get_auth_url.query import GetAuthUrlQuery
from app.features.oauth.get_auth_url.schemas import AuthUrlResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/apps/{app_id}/auth-url", response_model=AuthUrlResponse)
async def get_auth_url(
    app_id: uuid.UUID,
    external_user_id: str,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> AuthUrlResponse:
    auth_url = await mediator.send(
        GetAuthUrlQuery(
            app_id=app_id,
            current_app_id=current_app.id,
            external_user_id=external_user_id,
        ),
        deps,
    )
    return AuthUrlResponse(auth_url=auth_url)
