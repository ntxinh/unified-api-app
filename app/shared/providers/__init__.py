from fastapi import HTTPException

from app.shared.providers.base import Provider, TokenResult
from app.shared.providers.hubspot import HubSpotProvider

_PROVIDERS: dict[str, Provider] = {
    "hubspot": HubSpotProvider(),
}


def get_provider(name: str) -> Provider:
    provider = _PROVIDERS.get(name)
    if provider is None:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {name}")
    return provider


__all__ = ["Provider", "TokenResult", "get_provider"]
