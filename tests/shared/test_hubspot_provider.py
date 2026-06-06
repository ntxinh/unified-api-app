import base64
import hashlib
import hmac
import time

import respx
from httpx import Response

from app.shared.providers import get_provider
from app.shared.providers.hubspot import TOKEN_URL


def test_build_auth_url_contains_params():
    provider = get_provider("hubspot")
    url = provider.build_auth_url(
        client_id="cid",
        redirect_uri="https://unified.example.com/v1/oauth/callback",
        scopes=["crm.objects.contacts.read"],
        state="signed-state",
    )
    assert url.startswith("https://app.hubspot.com/oauth/authorize")
    assert "client_id=cid" in url
    assert "state=signed-state" in url


@respx.mock
async def test_exchange_code_returns_tokens():
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={
                "access_token": "at-1",
                "refresh_token": "rt-1",
                "expires_in": 1800,
                "token_type": "bearer",
            },
        )
    )
    provider = get_provider("hubspot")
    result = await provider.exchange_code(
        client_id="cid", client_secret="cs",
        redirect_uri="https://unified.example.com/v1/oauth/callback", code="auth-code",
    )
    assert result.access_token == "at-1"
    assert result.refresh_token == "rt-1"
    assert result.expires_at is not None


@respx.mock
async def test_refresh_returns_new_tokens():
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-2", "refresh_token": "rt-2", "expires_in": 1800},
        )
    )
    provider = get_provider("hubspot")
    result = await provider.refresh(client_id="cid", client_secret="cs", refresh_token="rt-1")
    assert result.access_token == "at-2"


def _sign_v3(secret: str, method: str, url: str, body: bytes, timestamp: str) -> str:
    base = f"{method}{url}{body.decode()}{timestamp}"
    return base64.b64encode(
        hmac.new(secret.encode(), base.encode(), hashlib.sha256).digest()
    ).decode()


def test_verify_webhook_accepts_valid_v3_signature():
    provider = get_provider("hubspot")
    body = b'[{"portalId": 123}]'
    url = "https://unified.example.com/v1/webhooks/hubspot"
    ts = str(int(time.time() * 1000))
    sig = _sign_v3("cs", "POST", url, body, ts)
    assert provider.verify_webhook(
        client_secret="cs", method="POST", url=url, body=body,
        headers={"x-hubspot-signature-v3": sig, "x-hubspot-request-timestamp": ts},
    )


def test_verify_webhook_rejects_bad_signature():
    provider = get_provider("hubspot")
    body = b"[]"
    url = "https://unified.example.com/v1/webhooks/hubspot"
    ts = str(int(time.time() * 1000))
    assert not provider.verify_webhook(
        client_secret="cs", method="POST", url=url, body=body,
        headers={"x-hubspot-signature-v3": "bogus", "x-hubspot-request-timestamp": ts},
    )
