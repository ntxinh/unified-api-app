import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, SignatureExpired

from app.features.oauth.callback.command import OAuthCallbackCommand
from app.models import App
from app.shared import mediator
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps
from app.shared.state import verify_state

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@router.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback(
    request: Request,
    state: str,
    code: str | None = None,
    error: str | None = None,
    deps: Deps = Depends(get_deps),
) -> HTMLResponse:
    if error is not None:
        # Provider denied. Resolve origins from state if it verifies; never trust unsigned input.
        allowed_origins: list[str] = []
        try:
            data = verify_state(deps.settings.state_secret, state)
            app = await deps.session.get(App, uuid.UUID(data["app_id"]))
            if app is not None:
                allowed_origins = app.allowed_origins or []
        except (BadSignature, SignatureExpired):
            pass
        return templates.TemplateResponse(
            request,
            "error.html",
            {"error": error, "allowed_origins": allowed_origins},
        )

    result = await mediator.send(OAuthCallbackCommand(code=code or "", state=state), deps)
    return templates.TemplateResponse(
        request,
        "success.html",
        {
            "connection_id": str(result.connection_id),
            "provider": result.provider,
            "allowed_origins": result.allowed_origins,
        },
    )
