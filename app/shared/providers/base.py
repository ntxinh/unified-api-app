from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol


@dataclass
class TokenResult:
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    scope: list[str]


def token_dict_to_result(token: dict) -> TokenResult:
    expires_at = None
    if token.get("expires_at"):
        expires_at = datetime.fromtimestamp(token["expires_at"], tz=UTC)
    return TokenResult(
        access_token=token["access_token"],
        refresh_token=token.get("refresh_token"),
        expires_at=expires_at,
        scope=str(token.get("scope", "")).split(),
    )


class Provider(Protocol):
    name: str

    def build_auth_url(
        self, *, client_id: str, redirect_uri: str, scopes: list[str], state: str
    ) -> str: ...

    async def exchange_code(
        self, *, client_id: str, client_secret: str, redirect_uri: str, code: str
    ) -> TokenResult: ...

    async def refresh(
        self, *, client_id: str, client_secret: str, refresh_token: str
    ) -> TokenResult: ...

    def verify_webhook(
        self, *, client_secret: str, method: str, url: str, body: bytes, headers: dict
    ) -> bool: ...

    async def get_provider_user_id(self, access_token: str) -> str | None: ...

    async def subscribe(self, *, access_token: str, webhook_url: str) -> str | None: ...
