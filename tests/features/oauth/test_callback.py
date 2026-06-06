import respx
from httpx import Response
from sqlalchemy import select

from app.shared.providers.hubspot import TOKEN_INFO_URL, TOKEN_URL
from app.models import Connection
from app.shared.config import get_settings
from app.shared.state import sign_state

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
    "allowed_origins": ["https://client.example.com"],
}


async def _setup(client):
    reg = (await client.post("/v1/apps", json=PAYLOAD)).json()
    # creates external user via auth-url
    await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url",
        params={"external_user_id": "user-1"},
        headers={"X-Api-Key": reg["api_key"]},
    )
    state = sign_state(
        get_settings().state_secret,
        {"app_id": reg["app_id"], "external_user_id": "user-1", "nonce": "n"},
    )
    return reg, state


@respx.mock
async def test_callback_creates_connection_and_renders_success(client, session):
    reg, state = await _setup(client)
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 1800},
        )
    )
    respx.get(TOKEN_INFO_URL.format(token="at-1")).mock(
        return_value=Response(200, json={"hub_id": 123})
    )
    resp = await client.get(
        "/v1/oauth/callback", params={"code": "auth-code", "state": state}
    )
    assert resp.status_code == 200
    assert "OAUTH_SUCCESS" in resp.text
    assert "https://client.example.com" in resp.text
    conn = await session.scalar(select(Connection))
    assert conn is not None
    assert conn.provider_user_id == "123"
    assert conn.access_token != "at-1"  # encrypted


async def test_callback_with_provider_error_renders_error_page(client):
    reg, state = await _setup(client)
    resp = await client.get(
        "/v1/oauth/callback", params={"error": "access_denied", "state": state}
    )
    assert resp.status_code == 200
    assert "OAUTH_ERROR" in resp.text


async def test_callback_with_invalid_state_is_400(client):
    resp = await client.get(
        "/v1/oauth/callback", params={"code": "c", "state": "tampered"}
    )
    assert resp.status_code == 400
