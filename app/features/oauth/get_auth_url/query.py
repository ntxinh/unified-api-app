import secrets
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select

from app.models import App, ExternalUser
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider
from app.shared.state import sign_state


@dataclass
class GetAuthUrlQuery:
    app_id: uuid.UUID
    current_app_id: uuid.UUID
    external_user_id: str


@handles(GetAuthUrlQuery)
async def handle_get_auth_url(query: GetAuthUrlQuery, deps: Deps) -> str:
    if query.app_id != query.current_app_id:
        raise HTTPException(status_code=404, detail="App not found")
    app = await deps.session.get(App, query.app_id)
    if app is None or not app.is_active:
        raise HTTPException(status_code=404, detail="App not found")

    user = await deps.session.scalar(
        select(ExternalUser).where(
            ExternalUser.app_id == app.id,
            ExternalUser.external_id == query.external_user_id,
        )
    )
    if user is None:
        user = ExternalUser(app_id=app.id, external_id=query.external_user_id)
        deps.session.add(user)
        await deps.session.commit()

    state = sign_state(
        deps.settings.state_secret,
        {
            "app_id": str(app.id),
            "external_user_id": query.external_user_id,
            "nonce": secrets.token_urlsafe(16),
        },
    )
    provider = get_provider(app.provider)
    return provider.build_auth_url(
        client_id=deps.crypto.decrypt(app.client_id),
        redirect_uri=f"{deps.settings.base_url}/v1/oauth/callback",
        scopes=app.scopes,
        state=state,
    )
