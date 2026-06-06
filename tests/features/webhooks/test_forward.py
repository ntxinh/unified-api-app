import httpx
import pytest
import respx
from httpx import Response

from app.features.webhooks.forward import forward_webhook
from tests.features.connections.helpers import make_connection


@respx.mock
async def test_forward_posts_to_app_webhook_url(session):
    app, _, conn = await make_connection(session)  # webhook_url set in helper
    route = respx.post("https://client.example.com/hooks").mock(
        return_value=Response(200)
    )
    await forward_webhook(
        {
            "connection_id": str(conn.id),
            "provider": "hubspot",
            "payload": [{"portalId": 123}],
            "headers": {},
            "received_at": "2026-06-06T12:00:00+00:00",
        },
        session,
    )
    assert route.called
    sent = route.calls.last.request
    assert b'"connection_id"' in sent.content


@respx.mock
async def test_forward_raises_on_non_2xx(session):
    app, _, conn = await make_connection(session)
    respx.post("https://client.example.com/hooks").mock(return_value=Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        await forward_webhook(
            {
                "connection_id": str(conn.id),
                "provider": "hubspot",
                "payload": [],
                "headers": {},
                "received_at": "2026-06-06T12:00:00+00:00",
            },
            session,
        )
