import base64
import hashlib
import hmac
import time

import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client

from app.shared.providers.base import TokenResult, token_dict_to_result

AUTH_URL = "https://app.hubspot.com/oauth/authorize"
TOKEN_URL = "https://api.hubapi.com/oauth/v1/token"
TOKEN_INFO_URL = "https://api.hubapi.com/oauth/v1/access-tokens/{token}"

SIGNATURE_TOLERANCE_MS = 300_000  # 5 minutes


class HubSpotProvider:
    name = "hubspot"

    def build_auth_url(
        self, *, client_id: str, redirect_uri: str, scopes: list[str], state: str
    ) -> str:
        client = AsyncOAuth2Client(
            client_id=client_id, redirect_uri=redirect_uri, scope=" ".join(scopes)
        )
        url, _ = client.create_authorization_url(AUTH_URL, state=state)
        return url

    async def exchange_code(
        self, *, client_id: str, client_secret: str, redirect_uri: str, code: str
    ) -> TokenResult:
        async with AsyncOAuth2Client(
            client_id=client_id, client_secret=client_secret, redirect_uri=redirect_uri
        ) as client:
            token = await client.fetch_token(
                TOKEN_URL, code=code, grant_type="authorization_code"
            )
        return token_dict_to_result(token)

    async def refresh(
        self, *, client_id: str, client_secret: str, refresh_token: str
    ) -> TokenResult:
        async with AsyncOAuth2Client(
            client_id=client_id, client_secret=client_secret
        ) as client:
            token = await client.refresh_token(TOKEN_URL, refresh_token=refresh_token)
        return token_dict_to_result(token)

    def verify_webhook(
        self, *, client_secret: str, method: str, url: str, body: bytes, headers: dict
    ) -> bool:
        # HubSpot v3 signature: base64(HMAC-SHA256(secret, method + url + body + timestamp))
        lower = {k.lower(): v for k, v in headers.items()}
        timestamp = lower.get("x-hubspot-request-timestamp", "")
        signature = lower.get("x-hubspot-signature-v3", "")
        if not timestamp or not signature:
            return False
        if abs(time.time() * 1000 - int(timestamp)) > SIGNATURE_TOLERANCE_MS:
            return False
        base = f"{method}{url}{body.decode()}{timestamp}"
        digest = hmac.new(client_secret.encode(), base.encode(), hashlib.sha256).digest()
        return hmac.compare_digest(base64.b64encode(digest).decode(), signature)

    async def get_provider_user_id(self, access_token: str) -> str | None:
        async with httpx.AsyncClient() as client:
            resp = await client.get(TOKEN_INFO_URL.format(token=access_token))
            resp.raise_for_status()
            return str(resp.json()["hub_id"])

    async def subscribe(self, *, access_token: str, webhook_url: str) -> str | None:
        # HubSpot webhook subscriptions are configured at the developer-app level
        # (HubSpot app settings UI / developer API key), not per access token.
        return None
