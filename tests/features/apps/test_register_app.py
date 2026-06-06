from sqlalchemy import select

from app.models import App
from app.shared.config import get_settings
from app.shared.encryption import TokenEncryption

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
    "webhook_url": "https://client.example.com/hooks",
    "allowed_origins": ["https://client.example.com"],
}


async def test_register_app_returns_id_and_api_key(client):
    resp = await client.post("/v1/apps", json=PAYLOAD)
    assert resp.status_code == 201
    body = resp.json()
    assert "app_id" in body
    assert len(body["api_key"]) >= 32


async def test_secrets_are_encrypted_at_rest(client, session):
    import uuid

    resp = await client.post("/v1/apps", json=PAYLOAD)
    app_id = uuid.UUID(resp.json()["app_id"])
    row = await session.scalar(select(App).where(App.id == app_id))
    assert row.client_secret != "hs-client-secret"
    crypto = TokenEncryption(get_settings().encryption_key)
    assert crypto.decrypt(row.client_secret) == "hs-client-secret"


async def test_rejects_unknown_provider(client):
    resp = await client.post("/v1/apps", json={**PAYLOAD, "provider": "salesforce"})
    assert resp.status_code == 422


async def test_rejects_wildcard_origin(client):
    resp = await client.post("/v1/apps", json={**PAYLOAD, "allowed_origins": ["*"]})
    assert resp.status_code == 422
