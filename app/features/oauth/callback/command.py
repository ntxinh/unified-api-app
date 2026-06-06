import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import select

from app.models import App, Connection, ExternalUser, WebhookSubscription
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider
from app.shared.state import verify_state


@dataclass
class OAuthCallbackCommand:
    code: str
    state: str


@dataclass
class CallbackResult:
    connection_id: uuid.UUID
    provider: str
    allowed_origins: list[str]


@handles(OAuthCallbackCommand)
async def handle_oauth_callback(cmd: OAuthCallbackCommand, deps: Deps) -> CallbackResult:
    try:
        data = verify_state(deps.settings.state_secret, cmd.state)
    except (BadSignature, SignatureExpired) as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired state") from exc

    app = await deps.session.get(App, uuid.UUID(data["app_id"]))
    if app is None or not app.is_active:
        raise HTTPException(status_code=400, detail="Unknown app")
    user = await deps.session.scalar(
        select(ExternalUser).where(
            ExternalUser.app_id == app.id,
            ExternalUser.external_id == data["external_user_id"],
        )
    )
    if user is None:
        raise HTTPException(status_code=400, detail="Unknown user")

    provider = get_provider(app.provider)
    tokens = await provider.exchange_code(
        client_id=deps.crypto.decrypt(app.client_id),
        client_secret=deps.crypto.decrypt(app.client_secret),
        redirect_uri=f"{deps.settings.base_url}/v1/oauth/callback",
        code=cmd.code,
    )
    provider_user_id = await provider.get_provider_user_id(tokens.access_token)

    # Upsert: one connection per (app, user) pair for MVP.
    connection = await deps.session.scalar(
        select(Connection).where(
            Connection.app_id == app.id, Connection.user_id == user.id
        )
    )
    if connection is None:
        connection = Connection(user_id=user.id, app_id=app.id, provider=app.provider)
        deps.session.add(connection)
    connection.access_token = deps.crypto.encrypt(tokens.access_token)
    connection.refresh_token = (
        deps.crypto.encrypt(tokens.refresh_token) if tokens.refresh_token else None
    )
    connection.token_expires_at = tokens.expires_at
    connection.scope = tokens.scope or app.scopes
    connection.provider_user_id = provider_user_id
    await deps.session.flush()

    if app.webhook_url:
        sub_id = await provider.subscribe(
            access_token=tokens.access_token, webhook_url=app.webhook_url
        )
        if sub_id:
            deps.session.add(
                WebhookSubscription(
                    connection_id=connection.id,
                    provider_subscription_id=sub_id,
                    provider=app.provider,
                )
            )

    await deps.session.commit()
    return CallbackResult(
        connection_id=connection.id,
        provider=app.provider,
        allowed_origins=app.allowed_origins or [],
    )
