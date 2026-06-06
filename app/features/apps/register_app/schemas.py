from typing import Literal

import uuid

from pydantic import BaseModel, field_validator

Provider = Literal["hubspot", "gmail", "microsoft_graph", "adobe_sign"]


class RegisterAppRequest(BaseModel):
    name: str
    provider: Provider
    client_id: str
    client_secret: str
    scopes: list[str]
    redirect_uri: str | None = None
    webhook_url: str | None = None
    allowed_origins: list[str] | None = None

    @field_validator("allowed_origins")
    @classmethod
    def origins_must_be_fully_qualified(cls, v: list[str] | None) -> list[str] | None:
        for origin in v or []:
            if not origin.startswith(("https://", "http://")) or "*" in origin:
                raise ValueError(f"invalid origin: {origin}")
        return v


class RegisterAppResponse(BaseModel):
    app_id: uuid.UUID
    api_key: str
