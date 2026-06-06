from fastapi import APIRouter, Depends

from app.features.apps.register_app.command import RegisterAppCommand
from app.features.apps.register_app.schemas import RegisterAppRequest, RegisterAppResponse
from app.shared import mediator
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.post("/apps", status_code=201, response_model=RegisterAppResponse)
async def register_app(
    body: RegisterAppRequest, deps: Deps = Depends(get_deps)
) -> RegisterAppResponse:
    app = await mediator.send(RegisterAppCommand(**body.model_dump()), deps)
    return RegisterAppResponse(app_id=app.id, api_key=app.api_key)
