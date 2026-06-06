import secrets
from dataclasses import dataclass

from app.models import App
from app.shared.mediator import Deps, handles


@dataclass
class RegisterAppCommand:
    name: str
    provider: str
    client_id: str
    client_secret: str
    scopes: list[str]
    redirect_uri: str | None
    webhook_url: str | None
    allowed_origins: list[str] | None


@handles(RegisterAppCommand)
async def handle_register_app(cmd: RegisterAppCommand, deps: Deps) -> App:
    app = App(
        name=cmd.name,
        provider=cmd.provider,
        client_id=deps.crypto.encrypt(cmd.client_id),
        client_secret=deps.crypto.encrypt(cmd.client_secret),
        scopes=cmd.scopes,
        redirect_uri=cmd.redirect_uri,
        webhook_url=cmd.webhook_url,
        allowed_origins=cmd.allowed_origins,
        api_key=secrets.token_urlsafe(32),
    )
    deps.session.add(app)
    await deps.session.commit()
    return app
