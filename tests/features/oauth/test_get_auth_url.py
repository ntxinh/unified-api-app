from sqlalchemy import select

from app.models import ExternalUser

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
}


async def _register(client):
    return (await client.post("/v1/apps", json=PAYLOAD)).json()


async def test_returns_auth_url_and_creates_external_user(client, session):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url",
        params={"external_user_id": "user-1"},
        headers={"X-Api-Key": reg["api_key"]},
    )
    assert resp.status_code == 200
    auth_url = resp.json()["auth_url"]
    assert auth_url.startswith("https://app.hubspot.com/oauth/authorize")
    assert "client_id=hs-client-id" in auth_url
    assert "state=" in auth_url
    user = await session.scalar(
        select(ExternalUser).where(ExternalUser.external_id == "user-1")
    )
    assert user is not None


async def test_requires_api_key(client):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url", params={"external_user_id": "u"}
    )
    assert resp.status_code == 401
