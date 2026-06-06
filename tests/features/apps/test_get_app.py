PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
}


async def _register(client):
    resp = await client.post("/v1/apps", json=PAYLOAD)
    return resp.json()


async def test_get_app_returns_details_without_secrets(client):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}", headers={"X-Api-Key": reg["api_key"]}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Acme CRM"
    assert "client_secret" not in body
    assert "api_key" not in body


async def test_missing_key_is_401(client):
    reg = await _register(client)
    resp = await client.get(f"/v1/apps/{reg['app_id']}")
    assert resp.status_code == 401


async def test_cannot_read_other_app(client):
    reg_a = await _register(client)
    reg_b = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg_a['app_id']}", headers={"X-Api-Key": reg_b["api_key"]}
    )
    assert resp.status_code == 404
