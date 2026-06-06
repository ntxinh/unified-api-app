import uuid

from pydantic import BaseModel


class AppDetailsResponse(BaseModel):
    app_id: uuid.UUID
    name: str
    provider: str
    scopes: list[str]
    redirect_uri: str | None
    webhook_url: str | None
    allowed_origins: list[str] | None
    is_active: bool
