from datetime import UTC, datetime, timedelta

from app.models import App, Connection, ExternalUser
from app.shared.config import get_settings
from app.shared.encryption import TokenEncryption


async def make_connection(
    session, *, expires_in_seconds=3600, refresh_token="rt-1", api_key="key-1"
):
    crypto = TokenEncryption(get_settings().encryption_key)
    app = App(
        name="A", provider="hubspot",
        client_id=crypto.encrypt("hs-client-id"),
        client_secret=crypto.encrypt("hs-client-secret"),
        scopes=["s"], api_key=api_key,
        webhook_url="https://client.example.com/hooks",
    )
    session.add(app)
    await session.flush()
    user = ExternalUser(app_id=app.id, external_id="user-1")
    session.add(user)
    await session.flush()
    conn = Connection(
        user_id=user.id, app_id=app.id, provider="hubspot",
        access_token=crypto.encrypt("at-1"),
        refresh_token=crypto.encrypt(refresh_token) if refresh_token else None,
        token_expires_at=datetime.now(UTC) + timedelta(seconds=expires_in_seconds),
        scope=["s"], provider_user_id="123",
    )
    session.add(conn)
    await session.commit()
    return app, user, conn
