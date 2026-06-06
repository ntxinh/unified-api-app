from datetime import datetime

from pydantic import BaseModel


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    provider: str
    scope: list[str] | None
