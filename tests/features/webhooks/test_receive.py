import base64
import hashlib
import hmac
import time

import pytest

import app.shared.messaging.factory as _mq_factory
from app.shared.messaging.factory import get_memory_queue
from tests.features.connections.helpers import make_connection


@pytest.fixture(autouse=True)
def reset_memory_queue():
    _mq_factory._memory_queue = None
    yield
    _mq_factory._memory_queue = None


URL_PATH = "/v1/webhooks/hubspot"


def _v3_headers(secret: str, url: str, body: bytes) -> dict:
    ts = str(int(time.time() * 1000))
    base = f"POST{url}{body.decode()}{ts}"
    sig = base64.b64encode(
        hmac.new(secret.encode(), base.encode(), hashlib.sha256).digest()
    ).decode()
    return {"x-hubspot-signature-v3": sig, "x-hubspot-request-timestamp": ts}


async def test_valid_webhook_enqueues_message(client, session):
    app, _, conn = await make_connection(session)  # provider_user_id == "123"
    body = b'[{"portalId": 123, "subscriptionType": "contact.creation"}]'
    # Must match the URL the endpoint sees (client fixture base_url is http://test).
    full_url = "http://test" + URL_PATH
    resp = await client.post(
        URL_PATH,
        content=body,
        headers={**_v3_headers("hs-client-secret", full_url, body),
                 "content-type": "application/json"},
    )
    assert resp.status_code == 200
    message = await get_memory_queue().get()
    assert message["connection_id"] == str(conn.id)
    assert message["provider"] == "hubspot"


async def test_invalid_signature_is_401(client, session):
    await make_connection(session)
    body = b'[{"portalId": 123}]'
    resp = await client.post(
        URL_PATH,
        content=body,
        headers={
            "x-hubspot-signature-v3": "bogus",
            "x-hubspot-request-timestamp": str(int(time.time() * 1000)),
            "content-type": "application/json",
        },
    )
    assert resp.status_code == 401


async def test_unknown_portal_is_200_noop(client, session):
    await make_connection(session)
    body = b'[{"portalId": 999}]'
    full_url = "http://test" + URL_PATH
    resp = await client.post(
        URL_PATH,
        content=body,
        headers={**_v3_headers("hs-client-secret", full_url, body),
                 "content-type": "application/json"},
    )
    assert resp.status_code == 200
