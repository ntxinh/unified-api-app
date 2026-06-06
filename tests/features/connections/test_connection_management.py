import respx
from httpx import Response
from sqlalchemy import select

from app.models import Connection
from app.shared.providers.hubspot import TOKEN_URL
from tests.features.connections.helpers import make_connection


@respx.mock
async def test_force_refresh(client, session):
    app, _, conn = await make_connection(session)  # not near expiry
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-forced", "refresh_token": "rt-2", "expires_in": 1800},
        )
    )
    resp = await client.post(
        f"/v1/connections/{conn.id}/refresh", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "at-forced"


async def test_delete_connection(client, session):
    app, _, conn = await make_connection(session)
    resp = await client.delete(
        f"/v1/connections/{conn.id}", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 204
    assert await session.scalar(select(Connection).where(Connection.id == conn.id)) is None


async def test_list_connections_for_external_user(client, session):
    app, user, conn = await make_connection(session)
    resp = await client.get(
        "/v1/external_users/user-1/connections", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["connections"]) == 1
    assert body["connections"][0]["connection_id"] == str(conn.id)
    assert "access_token" not in body["connections"][0]


async def test_delete_other_apps_connection_gets_404(client, session):
    from app.models import App

    _, _, conn = await make_connection(session)
    other = App(
        name="B", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-2",
    )
    session.add(other)
    await session.commit()
    resp = await client.delete(
        f"/v1/connections/{conn.id}", headers={"X-Api-Key": "key-2"}
    )
    assert resp.status_code == 404


async def test_list_connections_returns_empty_for_other_app(client, session):
    from app.models import App

    await make_connection(session)  # creates user-1 under key-1
    other = App(
        name="B", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-2",
    )
    session.add(other)
    await session.commit()
    resp = await client.get(
        "/v1/external_users/user-1/connections", headers={"X-Api-Key": "key-2"}
    )
    assert resp.status_code == 200
    assert resp.json()["connections"] == []
