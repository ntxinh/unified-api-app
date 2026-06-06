import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# Provider values: "hubspot" | "gmail" | "microsoft_graph" | "adobe_sign".
# Stored as String, validated at the API boundary by Pydantic (avoids PG enum migrations).


class App(Base):
    __tablename__ = "apps"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    client_id: Mapped[str] = mapped_column(Text, nullable=False)  # encrypted
    client_secret: Mapped[str] = mapped_column(Text, nullable=False)  # encrypted
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    redirect_uri: Mapped[str | None] = mapped_column(String)
    webhook_url: Mapped[str | None] = mapped_column(String)
    allowed_origins: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    api_key: Mapped[str] = mapped_column(String, unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
