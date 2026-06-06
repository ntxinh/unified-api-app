import uuid
from datetime import datetime

from pydantic import BaseModel


class ConnectionSummary(BaseModel):
    connection_id: uuid.UUID
    provider: str
    scope: list[str] | None
    token_expires_at: datetime | None
    created_at: datetime


class ConnectionListResponse(BaseModel):
    connections: list[ConnectionSummary]
