import time

import respx
from httpx import Response

from app.models import App
from app.shared.config import get_settings
from app.shared.encryption import TokenEncryption
from app.shared.providers.hubspot import TOKEN_URL
from tests.features.connections.helpers import make_connection


async def test_returns_decrypted_token(client, session):
    app, _, conn = await make_connection(session)
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["access_token"] == "at-1"
    assert body["provider"] == "hubspot"


@respx.mock
async def test_refreshes_when_near_expiry(client, session):
    app, _, conn = await make_connection(session, expires_in_seconds=60)
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={
                "access_token": "at-new",
                "refresh_token": "rt-new",
                "expires_in": 1800,
                "expires_at": int(time.time()) + 1800,
            },
        )
    )
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "at-new"
    # Verify persisted to DB
    await session.refresh(conn)
    crypto = TokenEncryption(get_settings().encryption_key)
    assert crypto.decrypt(conn.access_token) == "at-new"


async def test_other_apps_key_gets_404(client, session):
    _, _, conn = await make_connection(session)
    other = App(
        name="B", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-2",
    )
    session.add(other)
    await session.commit()
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-2"}
    )
    assert resp.status_code == 404
