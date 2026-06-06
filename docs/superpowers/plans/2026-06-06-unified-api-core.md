# Unified API Core (ASB + VSA, HubSpot provider) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Unified API token vault + webhook relay end-to-end (registration → popup OAuth → token retrieval/refresh → webhook receive/verify/queue/forward) with the HubSpot provider, Azure Service Bus messaging, and CI/CD.

**Architecture:** Vertical Slice Architecture — each use case is a directory under `app/features/` containing endpoint, command/query + handler, and schemas, dispatched through a ~50-line in-house mediator. Shared infrastructure (DB, encryption, messaging, provider adapters) lives in `app/shared/`. Queue is abstracted behind `QueuePublisher`: in-memory `asyncio.Queue` locally (consumer runs as a background task inside the API process), Azure Service Bus in production (separate worker process, native DLQ).

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2.0 async + asyncpg + Alembic, authlib, httpx, azure-servicebus, cryptography (Fernet), itsdangerous, pydantic-settings, structlog, uv + mise, pytest + respx, podman compose, GitHub Actions, Azure App Service Linux.

**Out of scope (follow-up plan):** Google/Microsoft/Adobe provider adapters (they implement the `Provider` protocol defined in Task 10), webhook payload normalization, rate limiting.

**Spec:** `docs/superpowers/specs/2026-06-06-unified-api-asb-vsa-design.md`. Detailed reference: `PLAN.md`.

**Prerequisites for running tests locally:** PostgreSQL reachable at `postgresql+asyncpg://user:pass@localhost:5432/unifiedapi` (Task 19 adds podman compose; until then run `podman run -d --name unified-db -e POSTGRES_DB=unifiedapi -e POSTGRES_USER=user -e POSTGRES_PASSWORD=pass -p 5432:5432 postgres:17`).

---

### Task 1: Project skeleton, config, logging, health endpoint

**Files:**
- Create: `pyproject.toml`, `.mise.toml`, `.env.example`, `.gitignore`
- Create: `app/__init__.py`, `app/main.py`
- Create: `app/shared/__init__.py`, `app/shared/config.py`, `app/shared/logging.py`
- Create: `tests/__init__.py`, `tests/test_health.py`

- [ ] **Step 1: Create tooling files**

`pyproject.toml`:

```toml
[project]
name = "unified-api"
version = "0.1.0"
requires-python = ">=3.14"
dependencies = [
    "fastapi",
    "uvicorn[standard]",
    "sqlalchemy[asyncio]",
    "asyncpg",
    "alembic",
    "pydantic-settings",
    "cryptography",
    "itsdangerous",
    "authlib",
    "httpx",
    "azure-servicebus",
    "structlog",
    "jinja2",
]

[dependency-groups]
dev = ["pytest", "pytest-asyncio", "respx", "ruff"]

[tool.pytest.ini_options]
asyncio_mode = "auto"

[tool.ruff]
line-length = 100
```

`.mise.toml`:

```toml
[tools]
python = "3.14"
uv = "latest"
```

`.env.example`:

```
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/unifiedapi
QUEUE_BACKEND=memory
SERVICE_BUS_CONNECTION_STRING=
SERVICE_BUS_QUEUE_NAME=webhook-events
ENCRYPTION_KEY=generate-with-Fernet.generate_key
API_KEY_HEADER=X-Api-Key
BASE_URL=http://localhost:8000
APP_ENV=development
```

`.gitignore`:

```
.venv/
__pycache__/
*.pyc
.env
.pytest_cache/
.ruff_cache/
```

Run: `mise install && uv sync`
Expected: lockfile `uv.lock` created, venv populated.

- [ ] **Step 2: Write the failing test**

`tests/__init__.py`: empty file.

`tests/test_health.py`:

```python
from httpx import ASGITransport, AsyncClient


async def test_health():
    from app.main import create_app

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/test_health.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app'` (or import error for `create_app`).

Note: tests need env vars; that's handled by `conftest.py` in Task 4. For this task set inline: `ENCRYPTION_KEY` is not needed yet because config is only instantiated lazily.

- [ ] **Step 4: Write implementation**

`app/__init__.py`, `app/shared/__init__.py`: empty files.

`app/shared/config.py`:

```python
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    queue_backend: str = "memory"  # "memory" | "servicebus"
    service_bus_connection_string: str = ""
    service_bus_queue_name: str = "webhook-events"
    encryption_key: str  # base64-encoded 32-byte Fernet key
    api_key_header: str = "X-Api-Key"
    base_url: str = "http://localhost:8000"
    app_env: str = "development"

    @property
    def state_secret(self) -> str:
        # Separate signing secret derived from the master key.
        return self.encryption_key + ":oauth-state"


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

`app/shared/logging.py`:

```python
import structlog


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
    )
```

`app/main.py`:

```python
from fastapi import APIRouter, FastAPI

from app.shared.logging import configure_logging


def create_v1_router() -> APIRouter:
    router = APIRouter(prefix="/v1")
    # Slice routers are included here as they are built (later tasks).
    return router


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="Unified API")
    app.include_router(create_v1_router())

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_health.py -v`
Expected: PASS (1 passed).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock .mise.toml .env.example .gitignore app tests
git commit -m "feat: project skeleton with config, structlog, health endpoint"
```

---

### Task 2: Encryption utility

**Files:**
- Create: `app/shared/encryption.py`
- Test: `tests/shared/test_encryption.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/__init__.py`: empty file.

`tests/shared/test_encryption.py`:

```python
from cryptography.fernet import Fernet

from app.shared.encryption import TokenEncryption


def test_encrypt_decrypt_round_trip():
    crypto = TokenEncryption(Fernet.generate_key().decode())
    ciphertext = crypto.encrypt("secret-token")
    assert ciphertext != "secret-token"
    assert crypto.decrypt(ciphertext) == "secret-token"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_encryption.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.shared.encryption'`.

- [ ] **Step 3: Write implementation**

`app/shared/encryption.py`:

```python
from cryptography.fernet import Fernet


class TokenEncryption:
    def __init__(self, key: str):
        self.fernet = Fernet(key.encode())

    def encrypt(self, data: str) -> str:
        return self.fernet.encrypt(data.encode()).decode()

    def decrypt(self, token: str) -> str:
        return self.fernet.decrypt(token.encode()).decode()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_encryption.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/shared/encryption.py tests/shared
git commit -m "feat: Fernet token encryption utility"
```

---

### Task 3: OAuth state signing

**Files:**
- Create: `app/shared/state.py`
- Test: `tests/shared/test_state.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/test_state.py`:

```python
import pytest
from itsdangerous import BadSignature

from app.shared.state import sign_state, verify_state


def test_sign_and_verify_round_trip():
    data = {"app_id": "a1", "external_user_id": "u1", "nonce": "n1"}
    state = sign_state("secret", data)
    assert verify_state("secret", state) == data


def test_tampered_state_rejected():
    state = sign_state("secret", {"app_id": "a1"})
    with pytest.raises(BadSignature):
        verify_state("secret", state + "x")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_state.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/state.py`:

```python
from itsdangerous import URLSafeTimedSerializer

STATE_MAX_AGE_SECONDS = 600  # 10 minutes


def sign_state(secret: str, data: dict) -> str:
    return URLSafeTimedSerializer(secret).dumps(data)


def verify_state(secret: str, state: str, max_age: int = STATE_MAX_AGE_SECONDS) -> dict:
    return URLSafeTimedSerializer(secret).loads(state, max_age=max_age)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_state.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/shared/state.py tests/shared/test_state.py
git commit -m "feat: signed OAuth state with 10-minute expiry"
```

---

### Task 4: Database engine, models, test fixtures

**Files:**
- Create: `app/shared/database.py`
- Create: `app/models/__init__.py`, `app/models/base.py`, `app/models/app.py`, `app/models/external_user.py`, `app/models/connection.py`, `app/models/webhook_subscription.py`
- Create: `tests/conftest.py`
- Test: `tests/models/test_models.py`

- [ ] **Step 1: Write conftest with env defaults and DB fixtures**

`tests/conftest.py`:

```python
import os

from cryptography.fernet import Fernet

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/unifiedapi"
)
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("QUEUE_BACKEND", "memory")
os.environ.setdefault("BASE_URL", "http://testserver")

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.base import Base
from app.shared.config import get_settings


@pytest.fixture
async def engine():
    import app.models  # noqa: F401 — register all models on Base.metadata

    engine = create_async_engine(get_settings().database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s


@pytest.fixture
async def client(engine):
    from app.main import create_app
    from app.shared.database import get_session as real_get_session

    app = create_app()
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with factory() as s:
            yield s

    app.dependency_overrides[real_get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
```

- [ ] **Step 2: Write the failing model test**

`tests/models/__init__.py`: empty file.

`tests/models/test_models.py`:

```python
from app.models import App, Connection, ExternalUser, WebhookSubscription


async def test_create_app_row(session):
    app = App(
        name="Acme CRM",
        provider="hubspot",
        client_id="enc-id",
        client_secret="enc-secret",
        scopes=["crm.objects.contacts.read"],
        api_key="key-123",
    )
    session.add(app)
    await session.commit()
    assert app.id is not None
    assert app.is_active is True
    assert app.created_at is not None


async def test_connection_and_subscription(session):
    app = App(
        name="A", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-456",
    )
    session.add(app)
    await session.flush()
    user = ExternalUser(app_id=app.id, external_id="user-1")
    session.add(user)
    await session.flush()
    conn = Connection(
        user_id=user.id, app_id=app.id, provider="hubspot",
        access_token="enc-at", refresh_token="enc-rt", scope=["s"],
        provider_user_id="12345",
    )
    session.add(conn)
    await session.flush()
    sub = WebhookSubscription(
        connection_id=conn.id, provider_subscription_id="sub-1", provider="hubspot"
    )
    session.add(sub)
    await session.commit()
    assert sub.id is not None
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/models/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models'`.

- [ ] **Step 4: Write implementation**

`app/shared/database.py`:

```python
from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.shared.config import get_settings


@lru_cache
def get_engine():
    return create_async_engine(get_settings().database_url)


@lru_cache
def get_session_factory():
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session
```

`app/models/base.py`:

```python
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
```

`app/models/app.py`:

```python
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
```

`app/models/external_user.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ExternalUser(Base):
    __tablename__ = "external_users"
    __table_args__ = (UniqueConstraint("app_id", "external_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    app_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("apps.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
```

`app/models/connection.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import ARRAY, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Connection(Base):
    __tablename__ = "connections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_users.id"), nullable=False
    )
    app_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("apps.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)  # encrypted
    refresh_token: Mapped[str | None] = mapped_column(Text)  # encrypted
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scope: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    provider_user_id: Mapped[str | None] = mapped_column(String, index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
```

`app/models/webhook_subscription.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WebhookSubscription(Base):
    __tablename__ = "webhook_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connections.id"), nullable=False
    )
    provider_subscription_id: Mapped[str] = mapped_column(
        String, unique=True, index=True
    )
    provider: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
```

`app/models/__init__.py`:

```python
from app.models.app import App
from app.models.base import Base
from app.models.connection import Connection
from app.models.external_user import ExternalUser
from app.models.webhook_subscription import WebhookSubscription

__all__ = ["App", "Base", "Connection", "ExternalUser", "WebhookSubscription"]
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/models -v` (requires local postgres — see Prerequisites)
Expected: PASS (2 passed).

- [ ] **Step 6: Commit**

```bash
git add app/shared/database.py app/models tests/conftest.py tests/models
git commit -m "feat: async DB engine and SQLAlchemy models with test fixtures"
```

---

### Task 5: Alembic migrations

**Files:**
- Create: `alembic.ini`, `migrations/` (via `alembic init`), first revision

- [ ] **Step 1: Initialize Alembic with async template**

Run: `uv run alembic init -t async migrations`
Expected: `alembic.ini` and `migrations/` created.

- [ ] **Step 2: Wire env.py to our metadata and settings**

In `migrations/env.py`, replace the `target_metadata = None` block with:

```python
import app.models  # noqa: F401 — register all models
from app.models.base import Base
from app.shared.config import get_settings

config.set_main_option("sqlalchemy.url", get_settings().database_url)
target_metadata = Base.metadata
```

- [ ] **Step 3: Generate and apply the initial migration**

Drop test-created tables first so autogenerate sees a clean slate, then:

Run:
```bash
uv run python -c "
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.models.base import Base
import app.models
from app.shared.config import get_settings
async def main():
    e = create_async_engine(get_settings().database_url)
    async with e.begin() as c:
        await c.run_sync(Base.metadata.drop_all)
asyncio.run(main())
"
uv run alembic revision --autogenerate -m "initial schema"
uv run alembic upgrade head
```
Expected: revision file in `migrations/versions/` creating `apps`, `external_users`, `connections`, `webhook_subscriptions`; upgrade succeeds.

- [ ] **Step 4: Verify**

Run: `uv run alembic current`
Expected: shows the head revision.

- [ ] **Step 5: Commit**

```bash
git add alembic.ini migrations
git commit -m "feat: alembic async migrations with initial schema"
```

---

### Task 6: Messaging — protocols and in-memory queue

**Files:**
- Create: `app/shared/messaging/__init__.py`, `app/shared/messaging/protocols.py`, `app/shared/messaging/memory.py`, `app/shared/messaging/factory.py`
- Test: `tests/shared/test_memory_queue.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/test_memory_queue.py`:

```python
from app.shared.messaging.memory import InMemoryQueue


async def test_publish_then_get():
    queue = InMemoryQueue()
    await queue.publish({"connection_id": "c1", "payload": [1]})
    message = await queue.get()
    assert message == {"connection_id": "c1", "payload": [1]}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_memory_queue.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/messaging/__init__.py`: empty file.

`app/shared/messaging/protocols.py`:

```python
from typing import Protocol


class QueuePublisher(Protocol):
    async def publish(self, message: dict) -> None: ...
```

`app/shared/messaging/memory.py`:

```python
import asyncio


class InMemoryQueue:
    """Local-dev/test queue. Single-process only — the consumer must run
    as a background task inside the same process (see app.main lifespan)."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[dict] = asyncio.Queue()

    async def publish(self, message: dict) -> None:
        await self._queue.put(message)

    async def get(self) -> dict:
        return await self._queue.get()
```

`app/shared/messaging/factory.py`:

```python
from app.shared.config import Settings
from app.shared.messaging.memory import InMemoryQueue
from app.shared.messaging.protocols import QueuePublisher

_memory_queue: InMemoryQueue | None = None


def get_memory_queue() -> InMemoryQueue:
    global _memory_queue
    if _memory_queue is None:
        _memory_queue = InMemoryQueue()
    return _memory_queue


def get_publisher(settings: Settings) -> QueuePublisher:
    if settings.queue_backend == "memory":
        return get_memory_queue()
    from app.shared.messaging.servicebus import ServiceBusPublisher  # Task 18

    return ServiceBusPublisher(
        settings.service_bus_connection_string, settings.service_bus_queue_name
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_memory_queue.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/shared/messaging tests/shared/test_memory_queue.py
git commit -m "feat: queue abstraction with in-memory implementation"
```

---

### Task 7: Mediator

**Files:**
- Create: `app/shared/mediator.py`, `app/shared/dependencies.py`
- Test: `tests/shared/test_mediator.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/test_mediator.py`:

```python
from dataclasses import dataclass

from app.shared import mediator


@dataclass
class FakeCommand:
    value: int


async def test_send_dispatches_to_registered_handler():
    @mediator.handles(FakeCommand)
    async def handle(cmd: FakeCommand, deps) -> int:
        return cmd.value * 2

    result = await mediator.send(FakeCommand(value=21), deps=None)
    assert result == 42
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_mediator.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/mediator.py`:

```python
"""In-house mediator. CQRS by naming convention: *Command mutates, *Query reads.
Handlers are async functions (message, deps: Deps) -> result, registered with @handles."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import Settings
from app.shared.encryption import TokenEncryption
from app.shared.messaging.protocols import QueuePublisher


@dataclass
class Deps:
    session: AsyncSession
    settings: Settings
    crypto: TokenEncryption
    publisher: QueuePublisher


Handler = Callable[[Any, Deps], Awaitable[Any]]

_handlers: dict[type, Handler] = {}


def handles(message_type: type) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        _handlers[message_type] = fn
        return fn

    return decorator


async def send(message: Any, deps: Deps) -> Any:
    handler = _handlers.get(type(message))
    if handler is None:
        raise LookupError(f"No handler registered for {type(message).__name__}")
    return await handler(message, deps)
```

`app/shared/dependencies.py`:

```python
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import get_settings
from app.shared.database import get_session
from app.shared.encryption import TokenEncryption
from app.shared.mediator import Deps
from app.shared.messaging.factory import get_publisher


async def get_deps(session: AsyncSession = Depends(get_session)) -> Deps:
    settings = get_settings()
    return Deps(
        session=session,
        settings=settings,
        crypto=TokenEncryption(settings.encryption_key),
        publisher=get_publisher(settings),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_mediator.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/shared/mediator.py app/shared/dependencies.py tests/shared/test_mediator.py
git commit -m "feat: in-house mediator with Deps container"
```

---

### Task 8: API key auth dependency

**Files:**
- Create: `app/shared/auth.py`
- Test: `tests/shared/test_auth.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/test_auth.py` (unit test against the resolver — endpoint-level 401 coverage lands in Task 10's tests):

```python
import pytest
from fastapi import HTTPException

from app.models import App
from app.shared.auth import resolve_app_by_key


async def test_resolve_valid_key(session):
    row = App(
        name="A", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="valid-key",
    )
    session.add(row)
    await session.commit()
    found = await resolve_app_by_key(session, "valid-key")
    assert found.id == row.id


async def test_resolve_invalid_key_raises_401(session):
    with pytest.raises(HTTPException) as exc:
        await resolve_app_by_key(session, "nope")
    assert exc.value.status_code == 401


async def test_resolve_missing_key_raises_401(session):
    with pytest.raises(HTTPException) as exc:
        await resolve_app_by_key(session, None)
    assert exc.value.status_code == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_auth.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/auth.py`:

```python
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import App
from app.shared.config import get_settings
from app.shared.database import get_session


async def resolve_app_by_key(session: AsyncSession, api_key: str | None) -> App:
    if not api_key:
        raise HTTPException(status_code=401, detail="Missing API key")
    app = await session.scalar(
        select(App).where(App.api_key == api_key, App.is_active.is_(True))
    )
    if app is None:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return app


async def get_current_app(
    request: Request, session: AsyncSession = Depends(get_session)
) -> App:
    api_key = request.headers.get(get_settings().api_key_header)
    return await resolve_app_by_key(session, api_key)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_auth.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/shared/auth.py tests/shared/test_auth.py
git commit -m "feat: API key auth dependency with tenant scoping"
```

---

### Task 9: Slice — register_app (POST /v1/apps)

**Files:**
- Create: `app/features/__init__.py`, `app/features/apps/__init__.py`
- Create: `app/features/apps/register_app/__init__.py`, `command.py`, `schemas.py`, `endpoint.py`
- Modify: `app/main.py` (include router)
- Test: `tests/features/apps/test_register_app.py`

- [ ] **Step 1: Write the failing test**

`tests/features/__init__.py`, `tests/features/apps/__init__.py`: empty files.

`tests/features/apps/test_register_app.py`:

```python
from sqlalchemy import select

from app.models import App
from app.shared.config import get_settings
from app.shared.encryption import TokenEncryption

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
    "webhook_url": "https://client.example.com/hooks",
    "allowed_origins": ["https://client.example.com"],
}


async def test_register_app_returns_id_and_api_key(client):
    resp = await client.post("/v1/apps", json=PAYLOAD)
    assert resp.status_code == 201
    body = resp.json()
    assert "app_id" in body
    assert len(body["api_key"]) >= 32


async def test_secrets_are_encrypted_at_rest(client, session):
    import uuid

    resp = await client.post("/v1/apps", json=PAYLOAD)
    app_id = uuid.UUID(resp.json()["app_id"])
    row = await session.scalar(select(App).where(App.id == app_id))
    assert row.client_secret != "hs-client-secret"
    crypto = TokenEncryption(get_settings().encryption_key)
    assert crypto.decrypt(row.client_secret) == "hs-client-secret"


async def test_rejects_unknown_provider(client):
    resp = await client.post("/v1/apps", json={**PAYLOAD, "provider": "salesforce"})
    assert resp.status_code == 422


async def test_rejects_wildcard_origin(client):
    resp = await client.post("/v1/apps", json={**PAYLOAD, "allowed_origins": ["*"]})
    assert resp.status_code == 422
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/apps/test_register_app.py -v`
Expected: FAIL — 404 (route does not exist) or import error.

- [ ] **Step 3: Write implementation**

`app/features/__init__.py`, `app/features/apps/__init__.py`, `app/features/apps/register_app/__init__.py`: empty files.

`app/features/apps/register_app/schemas.py`:

```python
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
```

`app/features/apps/register_app/command.py`:

```python
import secrets
from dataclasses import dataclass

from app.models import App
from app.shared.mediator import Deps, handles


@dataclass
class RegisterAppCommand:
    name: str
    provider: str
    client_id: str
    client_secret: str
    scopes: list[str]
    redirect_uri: str | None
    webhook_url: str | None
    allowed_origins: list[str] | None


@handles(RegisterAppCommand)
async def handle_register_app(cmd: RegisterAppCommand, deps: Deps) -> App:
    app = App(
        name=cmd.name,
        provider=cmd.provider,
        client_id=deps.crypto.encrypt(cmd.client_id),
        client_secret=deps.crypto.encrypt(cmd.client_secret),
        scopes=cmd.scopes,
        redirect_uri=cmd.redirect_uri,
        webhook_url=cmd.webhook_url,
        allowed_origins=cmd.allowed_origins,
        api_key=secrets.token_urlsafe(32),
    )
    deps.session.add(app)
    await deps.session.commit()
    return app
```

`app/features/apps/register_app/endpoint.py`:

```python
from fastapi import APIRouter, Depends

from app.features.apps.register_app.command import RegisterAppCommand
from app.features.apps.register_app.schemas import RegisterAppRequest, RegisterAppResponse
from app.shared import mediator
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.post("/apps", status_code=201, response_model=RegisterAppResponse)
async def register_app(
    body: RegisterAppRequest, deps: Deps = Depends(get_deps)
) -> RegisterAppResponse:
    app = await mediator.send(RegisterAppCommand(**body.model_dump()), deps)
    return RegisterAppResponse(app_id=app.id, api_key=app.api_key)
```

Modify `app/main.py` — replace `create_v1_router` with:

```python
def create_v1_router() -> APIRouter:
    from app.features.apps.register_app.endpoint import router as register_app_router

    router = APIRouter(prefix="/v1")
    router.include_router(register_app_router)
    return router
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/apps/test_register_app.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add app/features app/main.py tests/features
git commit -m "feat: register_app slice (POST /v1/apps)"
```

---

### Task 10: Slice — get_app (GET /v1/apps/{app_id})

**Files:**
- Create: `app/features/apps/get_app/__init__.py`, `query.py`, `schemas.py`, `endpoint.py`
- Modify: `app/main.py`
- Test: `tests/features/apps/test_get_app.py`

- [ ] **Step 1: Write the failing test**

`tests/features/apps/test_get_app.py`:

```python
PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
}


async def _register(client):
    resp = await client.post("/v1/apps", json=PAYLOAD)
    return resp.json()


async def test_get_app_returns_details_without_secrets(client):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}", headers={"X-Api-Key": reg["api_key"]}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Acme CRM"
    assert "client_secret" not in body
    assert "api_key" not in body


async def test_missing_key_is_401(client):
    reg = await _register(client)
    resp = await client.get(f"/v1/apps/{reg['app_id']}")
    assert resp.status_code == 401


async def test_cannot_read_other_app(client):
    reg_a = await _register(client)
    reg_b = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg_a['app_id']}", headers={"X-Api-Key": reg_b["api_key"]}
    )
    assert resp.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/apps/test_get_app.py -v`
Expected: FAIL — 404 route not found on the GET (status 404 but wrong reason: route absent — first test fails on missing keys in body).

- [ ] **Step 3: Write implementation**

`app/features/apps/get_app/__init__.py`: empty file.

`app/features/apps/get_app/schemas.py`:

```python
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
```

`app/features/apps/get_app/query.py`:

```python
import uuid
from dataclasses import dataclass

from fastapi import HTTPException

from app.models import App
from app.shared.mediator import Deps, handles


@dataclass
class GetAppQuery:
    app_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(GetAppQuery)
async def handle_get_app(query: GetAppQuery, deps: Deps) -> App:
    if query.app_id != query.current_app_id:
        raise HTTPException(status_code=404, detail="App not found")
    app = await deps.session.get(App, query.app_id)
    if app is None:
        raise HTTPException(status_code=404, detail="App not found")
    return app
```

`app/features/apps/get_app/endpoint.py`:

```python
import uuid

from fastapi import APIRouter, Depends

from app.features.apps.get_app.query import GetAppQuery
from app.features.apps.get_app.schemas import AppDetailsResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/apps/{app_id}", response_model=AppDetailsResponse)
async def get_app(
    app_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> AppDetailsResponse:
    app = await mediator.send(GetAppQuery(app_id=app_id, current_app_id=current_app.id), deps)
    return AppDetailsResponse(
        app_id=app.id,
        name=app.name,
        provider=app.provider,
        scopes=app.scopes,
        redirect_uri=app.redirect_uri,
        webhook_url=app.webhook_url,
        allowed_origins=app.allowed_origins,
        is_active=app.is_active,
    )
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.apps.get_app.endpoint import router as get_app_router
    router.include_router(get_app_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/apps -v`
Expected: PASS (all apps-slice tests).

- [ ] **Step 5: Commit**

```bash
git add app/features/apps/get_app app/main.py tests/features/apps/test_get_app.py
git commit -m "feat: get_app slice with tenant-scoped access"
```

---

### Task 11: Provider protocol + HubSpot adapter

**Files:**
- Create: `app/shared/providers/__init__.py`, `app/shared/providers/base.py`, `app/shared/providers/hubspot.py`
- Test: `tests/shared/test_hubspot_provider.py`

- [ ] **Step 1: Write the failing test**

`tests/shared/test_hubspot_provider.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_hubspot_provider.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/providers/base.py`:

```python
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
```

`app/shared/providers/hubspot.py`:

```python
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
```

`app/shared/providers/__init__.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_hubspot_provider.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add app/shared/providers tests/shared/test_hubspot_provider.py
git commit -m "feat: Provider protocol and HubSpot adapter (authlib, v3 webhook signature)"
```

---

### Task 12: Slice — get_auth_url (GET /v1/apps/{app_id}/auth-url)

**Files:**
- Create: `app/features/oauth/__init__.py`, `app/features/oauth/get_auth_url/__init__.py`, `query.py`, `schemas.py`, `endpoint.py`
- Modify: `app/main.py`
- Test: `tests/features/oauth/test_get_auth_url.py`

- [ ] **Step 1: Write the failing test**

`tests/features/oauth/__init__.py`: empty file.

`tests/features/oauth/test_get_auth_url.py`:

```python
from sqlalchemy import select

from app.models import ExternalUser

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
}


async def _register(client):
    return (await client.post("/v1/apps", json=PAYLOAD)).json()


async def test_returns_auth_url_and_creates_external_user(client, session):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url",
        params={"external_user_id": "user-1"},
        headers={"X-Api-Key": reg["api_key"]},
    )
    assert resp.status_code == 200
    auth_url = resp.json()["auth_url"]
    assert auth_url.startswith("https://app.hubspot.com/oauth/authorize")
    assert "client_id=hs-client-id" in auth_url
    assert "state=" in auth_url
    user = await session.scalar(
        select(ExternalUser).where(ExternalUser.external_id == "user-1")
    )
    assert user is not None


async def test_requires_api_key(client):
    reg = await _register(client)
    resp = await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url", params={"external_user_id": "u"}
    )
    assert resp.status_code == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/oauth/test_get_auth_url.py -v`
Expected: FAIL — 404 route not found.

- [ ] **Step 3: Write implementation**

`app/features/oauth/__init__.py`, `app/features/oauth/get_auth_url/__init__.py`: empty files.

`app/features/oauth/get_auth_url/schemas.py`:

```python
from pydantic import BaseModel


class AuthUrlResponse(BaseModel):
    auth_url: str
```

`app/features/oauth/get_auth_url/query.py`:

```python
import secrets
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select

from app.models import App, ExternalUser
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider
from app.shared.state import sign_state


@dataclass
class GetAuthUrlQuery:
    app_id: uuid.UUID
    current_app_id: uuid.UUID
    external_user_id: str


@handles(GetAuthUrlQuery)
async def handle_get_auth_url(query: GetAuthUrlQuery, deps: Deps) -> str:
    if query.app_id != query.current_app_id:
        raise HTTPException(status_code=404, detail="App not found")
    app = await deps.session.get(App, query.app_id)
    if app is None or not app.is_active:
        raise HTTPException(status_code=404, detail="App not found")

    user = await deps.session.scalar(
        select(ExternalUser).where(
            ExternalUser.app_id == app.id,
            ExternalUser.external_id == query.external_user_id,
        )
    )
    if user is None:
        user = ExternalUser(app_id=app.id, external_id=query.external_user_id)
        deps.session.add(user)
        await deps.session.commit()

    state = sign_state(
        deps.settings.state_secret,
        {
            "app_id": str(app.id),
            "external_user_id": query.external_user_id,
            "nonce": secrets.token_urlsafe(16),
        },
    )
    provider = get_provider(app.provider)
    return provider.build_auth_url(
        client_id=deps.crypto.decrypt(app.client_id),
        redirect_uri=f"{deps.settings.base_url}/v1/oauth/callback",
        scopes=app.scopes,
        state=state,
    )
```

`app/features/oauth/get_auth_url/endpoint.py`:

```python
import uuid

from fastapi import APIRouter, Depends

from app.features.oauth.get_auth_url.query import GetAuthUrlQuery
from app.features.oauth.get_auth_url.schemas import AuthUrlResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/apps/{app_id}/auth-url", response_model=AuthUrlResponse)
async def get_auth_url(
    app_id: uuid.UUID,
    external_user_id: str,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> AuthUrlResponse:
    auth_url = await mediator.send(
        GetAuthUrlQuery(
            app_id=app_id,
            current_app_id=current_app.id,
            external_user_id=external_user_id,
        ),
        deps,
    )
    return AuthUrlResponse(auth_url=auth_url)
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.oauth.get_auth_url.endpoint import router as auth_url_router
    router.include_router(auth_url_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/oauth/test_get_auth_url.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/features/oauth app/main.py tests/features/oauth
git commit -m "feat: get_auth_url slice with signed state"
```

---

### Task 13: Slice — oauth callback (GET /v1/oauth/callback)

**Files:**
- Create: `app/features/oauth/callback/__init__.py`, `command.py`, `endpoint.py`
- Create: `app/features/oauth/callback/templates/success.html`, `error.html`
- Modify: `app/main.py`
- Test: `tests/features/oauth/test_callback.py`

- [ ] **Step 1: Write the failing test**

`tests/features/oauth/test_callback.py`:

```python
import respx
from httpx import Response
from sqlalchemy import select

from app.shared.providers.hubspot import TOKEN_INFO_URL, TOKEN_URL
from app.models import Connection
from app.shared.config import get_settings
from app.shared.state import sign_state

PAYLOAD = {
    "name": "Acme CRM",
    "provider": "hubspot",
    "client_id": "hs-client-id",
    "client_secret": "hs-client-secret",
    "scopes": ["crm.objects.contacts.read"],
    "allowed_origins": ["https://client.example.com"],
}


async def _setup(client):
    reg = (await client.post("/v1/apps", json=PAYLOAD)).json()
    # creates external user via auth-url
    await client.get(
        f"/v1/apps/{reg['app_id']}/auth-url",
        params={"external_user_id": "user-1"},
        headers={"X-Api-Key": reg["api_key"]},
    )
    state = sign_state(
        get_settings().state_secret,
        {"app_id": reg["app_id"], "external_user_id": "user-1", "nonce": "n"},
    )
    return reg, state


@respx.mock
async def test_callback_creates_connection_and_renders_success(client, session):
    reg, state = await _setup(client)
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 1800},
        )
    )
    respx.get(TOKEN_INFO_URL.format(token="at-1")).mock(
        return_value=Response(200, json={"hub_id": 123})
    )
    resp = await client.get(
        "/v1/oauth/callback", params={"code": "auth-code", "state": state}
    )
    assert resp.status_code == 200
    assert "OAUTH_SUCCESS" in resp.text
    assert "https://client.example.com" in resp.text
    conn = await session.scalar(select(Connection))
    assert conn is not None
    assert conn.provider_user_id == "123"
    assert conn.access_token != "at-1"  # encrypted


async def test_callback_with_provider_error_renders_error_page(client):
    reg, state = await _setup(client)
    resp = await client.get(
        "/v1/oauth/callback", params={"error": "access_denied", "state": state}
    )
    assert resp.status_code == 200
    assert "OAUTH_ERROR" in resp.text


async def test_callback_with_invalid_state_is_400(client):
    resp = await client.get(
        "/v1/oauth/callback", params={"code": "c", "state": "tampered"}
    )
    assert resp.status_code == 400
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/oauth/test_callback.py -v`
Expected: FAIL — 404 route not found.

- [ ] **Step 3: Write implementation**

`app/features/oauth/callback/__init__.py`: empty file.

`app/features/oauth/callback/command.py`:

```python
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import select

from app.models import App, Connection, ExternalUser, WebhookSubscription
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider
from app.shared.state import verify_state


@dataclass
class OAuthCallbackCommand:
    code: str
    state: str


@dataclass
class CallbackResult:
    connection_id: uuid.UUID
    provider: str
    allowed_origins: list[str]


@handles(OAuthCallbackCommand)
async def handle_oauth_callback(cmd: OAuthCallbackCommand, deps: Deps) -> CallbackResult:
    try:
        data = verify_state(deps.settings.state_secret, cmd.state)
    except (BadSignature, SignatureExpired):
        raise HTTPException(status_code=400, detail="Invalid or expired state")

    app = await deps.session.get(App, uuid.UUID(data["app_id"]))
    if app is None or not app.is_active:
        raise HTTPException(status_code=400, detail="Unknown app")
    user = await deps.session.scalar(
        select(ExternalUser).where(
            ExternalUser.app_id == app.id,
            ExternalUser.external_id == data["external_user_id"],
        )
    )
    if user is None:
        raise HTTPException(status_code=400, detail="Unknown user")

    provider = get_provider(app.provider)
    tokens = await provider.exchange_code(
        client_id=deps.crypto.decrypt(app.client_id),
        client_secret=deps.crypto.decrypt(app.client_secret),
        redirect_uri=f"{deps.settings.base_url}/v1/oauth/callback",
        code=cmd.code,
    )
    provider_user_id = await provider.get_provider_user_id(tokens.access_token)

    # Upsert: one connection per (app, user) pair for MVP.
    connection = await deps.session.scalar(
        select(Connection).where(
            Connection.app_id == app.id, Connection.user_id == user.id
        )
    )
    if connection is None:
        connection = Connection(user_id=user.id, app_id=app.id, provider=app.provider)
        deps.session.add(connection)
    connection.access_token = deps.crypto.encrypt(tokens.access_token)
    connection.refresh_token = (
        deps.crypto.encrypt(tokens.refresh_token) if tokens.refresh_token else None
    )
    connection.token_expires_at = tokens.expires_at
    connection.scope = tokens.scope or app.scopes
    connection.provider_user_id = provider_user_id
    await deps.session.flush()

    if app.webhook_url:
        sub_id = await provider.subscribe(
            access_token=tokens.access_token, webhook_url=app.webhook_url
        )
        if sub_id:
            deps.session.add(
                WebhookSubscription(
                    connection_id=connection.id,
                    provider_subscription_id=sub_id,
                    provider=app.provider,
                )
            )

    await deps.session.commit()
    return CallbackResult(
        connection_id=connection.id,
        provider=app.provider,
        allowed_origins=app.allowed_origins or [],
    )
```

`app/features/oauth/callback/templates/success.html`:

```html
<!DOCTYPE html>
<html>
<head><title>Connection Successful</title></head>
<body>
  <p>{{ provider }} connected successfully! This window will close in 5 seconds.</p>
  <script>
    const connectionId = "{{ connection_id }}";
    const allowedOrigins = {{ allowed_origins | tojson }};
    if (window.opener && !window.opener.closed) {
      allowedOrigins.forEach(origin => {
        window.opener.postMessage(
          { type: 'OAUTH_SUCCESS', connection_id: connectionId }, origin
        );
      });
    }
    setTimeout(() => window.close(), 5000);
  </script>
</body>
</html>
```

`app/features/oauth/callback/templates/error.html`:

```html
<!DOCTYPE html>
<html>
<head><title>Connection Failed</title></head>
<body>
  <p>Connection failed: {{ error }}. You can close this window.</p>
  <script>
    const allowedOrigins = {{ allowed_origins | tojson }};
    if (window.opener && !window.opener.closed) {
      allowedOrigins.forEach(origin => {
        window.opener.postMessage({ type: 'OAUTH_ERROR', error: "{{ error }}" }, origin);
      });
    }
    setTimeout(() => window.close(), 5000);
  </script>
</body>
</html>
```

`app/features/oauth/callback/endpoint.py`:

```python
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, SignatureExpired

from app.features.oauth.callback.command import OAuthCallbackCommand
from app.models import App
from app.shared import mediator
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps
from app.shared.state import verify_state

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@router.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback(
    request: Request,
    state: str,
    code: str | None = None,
    error: str | None = None,
    deps: Deps = Depends(get_deps),
) -> HTMLResponse:
    if error is not None:
        # Provider denied. Resolve origins from state if it verifies; never trust unsigned input.
        allowed_origins: list[str] = []
        try:
            data = verify_state(deps.settings.state_secret, state)
            app = await deps.session.get(App, uuid.UUID(data["app_id"]))
            if app is not None:
                allowed_origins = app.allowed_origins or []
        except (BadSignature, SignatureExpired):
            pass
        return templates.TemplateResponse(
            request,
            "error.html",
            {"error": error, "allowed_origins": allowed_origins},
        )

    result = await mediator.send(OAuthCallbackCommand(code=code or "", state=state), deps)
    return templates.TemplateResponse(
        request,
        "success.html",
        {
            "connection_id": str(result.connection_id),
            "provider": result.provider,
            "allowed_origins": result.allowed_origins,
        },
    )
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.oauth.callback.endpoint import router as callback_router
    router.include_router(callback_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/oauth/test_callback.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```bash
git add app/features/oauth/callback app/main.py tests/features/oauth/test_callback.py
git commit -m "feat: oauth callback slice with popup success/error pages"
```

---

### Task 14: Slice — get_token (GET /v1/connections/{id}/token) with auto-refresh

**Files:**
- Create: `app/features/connections/__init__.py`, `app/features/connections/get_token/__init__.py`, `query.py`, `schemas.py`, `endpoint.py`
- Create: `tests/features/connections/helpers.py`
- Modify: `app/main.py`
- Test: `tests/features/connections/test_get_token.py`

- [ ] **Step 1: Write the test helper and failing test**

`tests/features/connections/__init__.py`: empty file.

`tests/features/connections/helpers.py`:

```python
from datetime import UTC, datetime, timedelta

from app.models import App, Connection, ExternalUser
from app.shared.config import get_settings
from app.shared.encryption import TokenEncryption


async def make_connection(session, *, expires_in_seconds=3600, refresh_token="rt-1"):
    crypto = TokenEncryption(get_settings().encryption_key)
    app = App(
        name="A", provider="hubspot",
        client_id=crypto.encrypt("hs-client-id"),
        client_secret=crypto.encrypt("hs-client-secret"),
        scopes=["s"], api_key="key-1",
        webhook_url="https://client.example.com/hooks",
    )
    session.add(app)
    await session.flush()
    user = ExternalUser(app_id=app.id, external_id="user-1")
    session.add(user)
    await session.flush()
    conn = Connection(
        user_id=user.id, app_id=app.id, provider="hubspot",
        access_token=crypto.encrypt("at-1"),
        refresh_token=crypto.encrypt(refresh_token) if refresh_token else None,
        token_expires_at=datetime.now(UTC) + timedelta(seconds=expires_in_seconds),
        scope=["s"], provider_user_id="123",
    )
    session.add(conn)
    await session.commit()
    return app, user, conn
```

`tests/features/connections/test_get_token.py`:

```python
import respx
from httpx import Response

from app.shared.providers.hubspot import TOKEN_URL
from tests.features.connections.helpers import make_connection


async def test_returns_decrypted_token(client, session):
    app, _, conn = await make_connection(session)
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["access_token"] == "at-1"
    assert body["provider"] == "hubspot"


@respx.mock
async def test_refreshes_when_near_expiry(client, session):
    app, _, conn = await make_connection(session, expires_in_seconds=60)
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-new", "refresh_token": "rt-new", "expires_in": 1800},
        )
    )
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "at-new"


async def test_other_apps_key_gets_404(client, session):
    from app.models import App

    _, _, conn = await make_connection(session)
    other = App(
        name="B", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-2",
    )
    session.add(other)
    await session.commit()
    resp = await client.get(
        f"/v1/connections/{conn.id}/token", headers={"X-Api-Key": "key-2"}
    )
    assert resp.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/connections/test_get_token.py -v`
Expected: FAIL — 404 route not found (first test asserts on body, fails).

- [ ] **Step 3: Write implementation**

`app/features/connections/__init__.py`, `app/features/connections/get_token/__init__.py`: empty files.

`app/features/connections/get_token/schemas.py`:

```python
from datetime import datetime

from pydantic import BaseModel


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    provider: str
    scope: list[str] | None
```

`app/features/connections/get_token/query.py`:

```python
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

from app.models import App, Connection
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider

REFRESH_WINDOW = timedelta(minutes=5)


@dataclass
class GetTokenQuery:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


async def load_owned_connection(
    deps: Deps, connection_id: uuid.UUID, current_app_id: uuid.UUID
) -> Connection:
    connection = await deps.session.get(Connection, connection_id)
    if connection is None or connection.app_id != current_app_id:
        raise HTTPException(status_code=404, detail="Connection not found")
    return connection


async def refresh_connection_tokens(deps: Deps, connection: Connection) -> None:
    """Refresh via provider and persist re-encrypted tokens. Raises on provider error."""
    app = await deps.session.get(App, connection.app_id)
    provider = get_provider(connection.provider)
    result = await provider.refresh(
        client_id=deps.crypto.decrypt(app.client_id),
        client_secret=deps.crypto.decrypt(app.client_secret),
        refresh_token=deps.crypto.decrypt(connection.refresh_token),
    )
    connection.access_token = deps.crypto.encrypt(result.access_token)
    if result.refresh_token:
        connection.refresh_token = deps.crypto.encrypt(result.refresh_token)
    connection.token_expires_at = result.expires_at
    await deps.session.commit()


def _needs_refresh(connection: Connection) -> bool:
    if connection.refresh_token is None or connection.token_expires_at is None:
        return False
    expires_at = connection.token_expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC) + REFRESH_WINDOW


@handles(GetTokenQuery)
async def handle_get_token(query: GetTokenQuery, deps: Deps) -> Connection:
    connection = await load_owned_connection(deps, query.connection_id, query.current_app_id)
    if _needs_refresh(connection):
        try:
            await refresh_connection_tokens(deps, connection)
        except Exception:
            # Refresh failed: return current tokens; client handles expiry.
            await deps.session.rollback()
    return connection
```

`app/features/connections/get_token/endpoint.py`:

```python
import uuid

from fastapi import APIRouter, Depends

from app.features.connections.get_token.query import GetTokenQuery
from app.features.connections.get_token.schemas import TokenResponse
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get("/connections/{connection_id}/token", response_model=TokenResponse)
async def get_token(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> TokenResponse:
    connection = await mediator.send(
        GetTokenQuery(connection_id=connection_id, current_app_id=current_app.id), deps
    )
    return TokenResponse(
        access_token=deps.crypto.decrypt(connection.access_token),
        refresh_token=(
            deps.crypto.decrypt(connection.refresh_token)
            if connection.refresh_token
            else None
        ),
        expires_at=connection.token_expires_at,
        provider=connection.provider,
        scope=connection.scope,
    )
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.connections.get_token.endpoint import router as get_token_router
    router.include_router(get_token_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/connections/test_get_token.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```bash
git add app/features/connections app/main.py tests/features/connections
git commit -m "feat: get_token slice with 5-minute auto-refresh window"
```

---

### Task 15: Slices — refresh_token, delete_connection, list_connections

**Files:**
- Create: `app/features/connections/refresh_token/__init__.py`, `command.py`, `endpoint.py`
- Create: `app/features/connections/delete_connection/__init__.py`, `command.py`, `endpoint.py`
- Create: `app/features/connections/list_connections/__init__.py`, `query.py`, `schemas.py`, `endpoint.py`
- Modify: `app/main.py`
- Test: `tests/features/connections/test_connection_management.py`

- [ ] **Step 1: Write the failing test**

`tests/features/connections/test_connection_management.py`:

```python
import respx
from httpx import Response
from sqlalchemy import select

from app.models import Connection
from app.shared.providers.hubspot import TOKEN_URL
from tests.features.connections.helpers import make_connection


@respx.mock
async def test_force_refresh(client, session):
    app, _, conn = await make_connection(session)  # not near expiry
    respx.post(TOKEN_URL).mock(
        return_value=Response(
            200,
            json={"access_token": "at-forced", "refresh_token": "rt-2", "expires_in": 1800},
        )
    )
    resp = await client.post(
        f"/v1/connections/{conn.id}/refresh", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "at-forced"


async def test_delete_connection(client, session):
    app, _, conn = await make_connection(session)
    resp = await client.delete(
        f"/v1/connections/{conn.id}", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 204
    assert await session.scalar(select(Connection).where(Connection.id == conn.id)) is None


async def test_list_connections_for_external_user(client, session):
    app, user, conn = await make_connection(session)
    resp = await client.get(
        "/v1/external_users/user-1/connections", headers={"X-Api-Key": "key-1"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["connections"]) == 1
    assert body["connections"][0]["connection_id"] == str(conn.id)
    assert "access_token" not in body["connections"][0]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/connections/test_connection_management.py -v`
Expected: FAIL — 404/405 routes not found.

- [ ] **Step 3: Write implementation**

`app/features/connections/refresh_token/__init__.py`: empty file.

`app/features/connections/refresh_token/command.py`:

```python
import uuid
from dataclasses import dataclass

from app.features.connections.get_token.query import (
    load_owned_connection,
    refresh_connection_tokens,
)
from app.models import Connection
from app.shared.mediator import Deps, handles


@dataclass
class RefreshTokenCommand:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(RefreshTokenCommand)
async def handle_refresh_token(cmd: RefreshTokenCommand, deps: Deps) -> Connection:
    connection = await load_owned_connection(deps, cmd.connection_id, cmd.current_app_id)
    await refresh_connection_tokens(deps, connection)
    return connection
```

`app/features/connections/refresh_token/endpoint.py`:

```python
import uuid

from fastapi import APIRouter, Depends

from app.features.connections.get_token.schemas import TokenResponse
from app.features.connections.refresh_token.command import RefreshTokenCommand
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.post("/connections/{connection_id}/refresh", response_model=TokenResponse)
async def refresh_token(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> TokenResponse:
    connection = await mediator.send(
        RefreshTokenCommand(connection_id=connection_id, current_app_id=current_app.id),
        deps,
    )
    return TokenResponse(
        access_token=deps.crypto.decrypt(connection.access_token),
        refresh_token=(
            deps.crypto.decrypt(connection.refresh_token)
            if connection.refresh_token
            else None
        ),
        expires_at=connection.token_expires_at,
        provider=connection.provider,
        scope=connection.scope,
    )
```

`app/features/connections/delete_connection/__init__.py`: empty file.

`app/features/connections/delete_connection/command.py`:

```python
import uuid
from dataclasses import dataclass

import structlog
from sqlalchemy import delete as sql_delete

from app.features.connections.get_token.query import load_owned_connection
from app.models import WebhookSubscription
from app.shared.mediator import Deps, handles

log = structlog.get_logger()


@dataclass
class DeleteConnectionCommand:
    connection_id: uuid.UUID
    current_app_id: uuid.UUID


@handles(DeleteConnectionCommand)
async def handle_delete_connection(cmd: DeleteConnectionCommand, deps: Deps) -> None:
    connection = await load_owned_connection(deps, cmd.connection_id, cmd.current_app_id)
    # Provider-side revocation is best-effort and provider-specific; HubSpot offers
    # DELETE /oauth/v1/refresh-tokens/{token} — added when the adapter grows a revoke().
    await deps.session.execute(
        sql_delete(WebhookSubscription).where(
            WebhookSubscription.connection_id == connection.id
        )
    )
    await deps.session.delete(connection)
    await deps.session.commit()
    log.info("connection_deleted", connection_id=str(cmd.connection_id))
```

`app/features/connections/delete_connection/endpoint.py`:

```python
import uuid

from fastapi import APIRouter, Depends

from app.features.connections.delete_connection.command import DeleteConnectionCommand
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(
    connection_id: uuid.UUID,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> None:
    await mediator.send(
        DeleteConnectionCommand(
            connection_id=connection_id, current_app_id=current_app.id
        ),
        deps,
    )
```

`app/features/connections/list_connections/__init__.py`: empty file.

`app/features/connections/list_connections/schemas.py`:

```python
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
```

`app/features/connections/list_connections/query.py`:

```python
import uuid
from dataclasses import dataclass

from sqlalchemy import select

from app.models import Connection, ExternalUser
from app.shared.mediator import Deps, handles


@dataclass
class ListConnectionsQuery:
    external_user_id: str
    current_app_id: uuid.UUID


@handles(ListConnectionsQuery)
async def handle_list_connections(
    query: ListConnectionsQuery, deps: Deps
) -> list[Connection]:
    rows = await deps.session.scalars(
        select(Connection)
        .join(ExternalUser, Connection.user_id == ExternalUser.id)
        .where(
            ExternalUser.external_id == query.external_user_id,
            Connection.app_id == query.current_app_id,
        )
    )
    return list(rows)
```

`app/features/connections/list_connections/endpoint.py`:

```python
from fastapi import APIRouter, Depends

from app.features.connections.list_connections.query import ListConnectionsQuery
from app.features.connections.list_connections.schemas import (
    ConnectionListResponse,
    ConnectionSummary,
)
from app.models import App
from app.shared import mediator
from app.shared.auth import get_current_app
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.get(
    "/external_users/{external_user_id}/connections",
    response_model=ConnectionListResponse,
)
async def list_connections(
    external_user_id: str,
    current_app: App = Depends(get_current_app),
    deps: Deps = Depends(get_deps),
) -> ConnectionListResponse:
    connections = await mediator.send(
        ListConnectionsQuery(
            external_user_id=external_user_id, current_app_id=current_app.id
        ),
        deps,
    )
    return ConnectionListResponse(
        connections=[
            ConnectionSummary(
                connection_id=c.id,
                provider=c.provider,
                scope=c.scope,
                token_expires_at=c.token_expires_at,
                created_at=c.created_at,
            )
            for c in connections
        ]
    )
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.connections.refresh_token.endpoint import router as refresh_router
    from app.features.connections.delete_connection.endpoint import router as delete_router
    from app.features.connections.list_connections.endpoint import router as list_router
    router.include_router(refresh_router)
    router.include_router(delete_router)
    router.include_router(list_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/connections -v`
Expected: PASS (all connection tests).

- [ ] **Step 5: Commit**

```bash
git add app/features/connections app/main.py tests/features/connections
git commit -m "feat: refresh_token, delete_connection, list_connections slices"
```

---

### Task 16: Slice — webhook receive (POST /v1/webhooks/{provider})

**Files:**
- Create: `app/features/webhooks/__init__.py`, `app/features/webhooks/receive/__init__.py`, `command.py`, `endpoint.py`
- Modify: `app/main.py`
- Test: `tests/features/webhooks/test_receive.py`

- [ ] **Step 1: Write the failing test**

`tests/features/webhooks/__init__.py`: empty file.

`tests/features/webhooks/test_receive.py`:

```python
import base64
import hashlib
import hmac
import time

from app.shared.messaging.factory import get_memory_queue
from tests.features.connections.helpers import make_connection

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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/webhooks/test_receive.py -v`
Expected: FAIL — 404 route not found.

- [ ] **Step 3: Write implementation**

`app/features/webhooks/__init__.py`, `app/features/webhooks/receive/__init__.py`: empty files.

`app/features/webhooks/receive/command.py`:

```python
import json
from dataclasses import dataclass

import structlog
from sqlalchemy import select

from app.models import App, Connection
from app.shared.mediator import Deps, handles
from app.shared.providers import get_provider

log = structlog.get_logger()


@dataclass
class ReceiveWebhookCommand:
    provider: str
    method: str
    url: str
    body: bytes
    headers: dict
    received_at: str


@dataclass
class ReceiveResult:
    matched: int
    delivered: int


def _extract_account_ids(provider: str, events: list) -> set[str]:
    # HubSpot identifies the account by portalId. Other providers add their
    # own extraction here (follow-up plan).
    if provider == "hubspot":
        return {str(e["portalId"]) for e in events if isinstance(e, dict) and "portalId" in e}
    return set()


@handles(ReceiveWebhookCommand)
async def handle_receive_webhook(cmd: ReceiveWebhookCommand, deps: Deps) -> ReceiveResult:
    provider = get_provider(cmd.provider)
    try:
        events = json.loads(cmd.body)
    except json.JSONDecodeError:
        return ReceiveResult(matched=0, delivered=0)
    if not isinstance(events, list):
        events = [events]

    account_ids = _extract_account_ids(cmd.provider, events)
    if not account_ids:
        return ReceiveResult(matched=0, delivered=0)

    rows = (
        await deps.session.execute(
            select(Connection, App)
            .join(App, Connection.app_id == App.id)
            .where(
                Connection.provider == cmd.provider,
                Connection.provider_user_id.in_(account_ids),
                App.is_active.is_(True),
            )
        )
    ).all()

    delivered = 0
    for connection, app in rows:
        secret = deps.crypto.decrypt(app.client_secret)
        if not provider.verify_webhook(
            client_secret=secret,
            method=cmd.method,
            url=cmd.url,
            body=cmd.body,
            headers=cmd.headers,
        ):
            log.warning("webhook_signature_invalid", connection_id=str(connection.id))
            continue
        await deps.publisher.publish(
            {
                "connection_id": str(connection.id),
                "provider": cmd.provider,
                "payload": events,
                "headers": dict(cmd.headers),
                "received_at": cmd.received_at,
            }
        )
        delivered += 1
    return ReceiveResult(matched=len(rows), delivered=delivered)
```

`app/features/webhooks/receive/endpoint.py`:

```python
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.features.webhooks.receive.command import ReceiveWebhookCommand
from app.shared import mediator
from app.shared.dependencies import get_deps
from app.shared.mediator import Deps

router = APIRouter()


@router.post("/webhooks/{provider}")
async def receive_webhook(
    provider: str, request: Request, deps: Deps = Depends(get_deps)
) -> Response:
    body = await request.body()
    result = await mediator.send(
        ReceiveWebhookCommand(
            provider=provider,
            method="POST",
            url=str(request.url),
            body=body,
            headers=dict(request.headers),
            received_at=datetime.now(UTC).isoformat(),
        ),
        deps,
    )
    if result.matched > 0 and result.delivered == 0:
        raise HTTPException(status_code=401, detail="Signature verification failed")
    return Response(status_code=200)
```

In `app/main.py` `create_v1_router`, add:

```python
    from app.features.webhooks.receive.endpoint import router as webhooks_router
    router.include_router(webhooks_router)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/features/webhooks/test_receive.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```bash
git add app/features/webhooks app/main.py tests/features/webhooks
git commit -m "feat: webhook receive slice with signature verification and enqueue"
```

---

### Task 17: Forwarding + in-process memory consumer

**Files:**
- Create: `app/features/webhooks/forward.py`
- Modify: `app/main.py` (lifespan starts memory consumer)
- Test: `tests/features/webhooks/test_forward.py`

- [ ] **Step 1: Write the failing test**

`tests/features/webhooks/test_forward.py`:

```python
import pytest
import respx
from httpx import Response

from app.features.webhooks.forward import forward_webhook
from tests.features.connections.helpers import make_connection


@respx.mock
async def test_forward_posts_to_app_webhook_url(session):
    app, _, conn = await make_connection(session)  # webhook_url set in helper
    route = respx.post("https://client.example.com/hooks").mock(
        return_value=Response(200)
    )
    await forward_webhook(
        {
            "connection_id": str(conn.id),
            "provider": "hubspot",
            "payload": [{"portalId": 123}],
            "headers": {},
            "received_at": "2026-06-06T12:00:00+00:00",
        },
        session,
    )
    assert route.called
    sent = route.calls.last.request
    assert b'"connection_id"' in sent.content


@respx.mock
async def test_forward_raises_on_non_2xx(session):
    app, _, conn = await make_connection(session)
    respx.post("https://client.example.com/hooks").mock(return_value=Response(500))
    with pytest.raises(Exception):
        await forward_webhook(
            {
                "connection_id": str(conn.id),
                "provider": "hubspot",
                "payload": [],
                "headers": {},
                "received_at": "2026-06-06T12:00:00+00:00",
            },
            session,
        )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/features/webhooks/test_forward.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/features/webhooks/forward.py`:

```python
import asyncio
import uuid

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import App, Connection
from app.shared.messaging.memory import InMemoryQueue

log = structlog.get_logger()


async def forward_webhook(message: dict, session: AsyncSession) -> None:
    """POST the relayed event to the owning app's webhook_url. Raises on failure
    so the queue layer retries (ASB abandon/redeliver; memory consumer logs)."""
    connection = await session.get(Connection, uuid.UUID(message["connection_id"]))
    if connection is None:
        log.warning("forward_skipped_missing_connection", **message)
        return
    app = await session.get(App, connection.app_id)
    if app is None or not app.webhook_url:
        log.warning("forward_skipped_no_webhook_url", connection_id=message["connection_id"])
        return
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            app.webhook_url,
            json={
                "connection_id": message["connection_id"],
                "provider": message["provider"],
                "payload": message["payload"],
                "received_at": message["received_at"],
            },
        )
        resp.raise_for_status()
    log.info("webhook_forwarded", connection_id=message["connection_id"])


async def run_memory_consumer(queue: InMemoryQueue, session_factory) -> None:
    """Local-dev consumer: drains the in-memory queue inside the API process.
    No redelivery/DLQ semantics — production uses the ASB worker (app/worker.py)."""
    while True:
        message = await queue.get()
        try:
            async with session_factory() as session:
                await forward_webhook(message, session)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("webhook_forward_failed", connection_id=message.get("connection_id"))
```

Modify `app/main.py` — add lifespan:

```python
import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.shared.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.features.webhooks.forward import run_memory_consumer
    from app.shared.config import get_settings
    from app.shared.database import get_session_factory
    from app.shared.messaging.factory import get_memory_queue

    settings = get_settings()
    consumer_task = None
    if settings.queue_backend == "memory":
        consumer_task = asyncio.create_task(
            run_memory_consumer(get_memory_queue(), get_session_factory())
        )
    yield
    if consumer_task:
        consumer_task.cancel()
```

and pass it to FastAPI in `create_app`:

```python
    app = FastAPI(title="Unified API", lifespan=lifespan)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/features/webhooks -v`
Expected: PASS. Also run full suite: `uv run pytest -v` — all green (lifespan consumer must not break existing tests; note `ASGITransport` does not run lifespan by default, so tests are unaffected).

- [ ] **Step 5: Commit**

```bash
git add app/features/webhooks/forward.py app/main.py tests/features/webhooks/test_forward.py
git commit -m "feat: webhook forwarding and in-process memory consumer"
```

---

### Task 18: Azure Service Bus publisher + worker entrypoint

**Files:**
- Create: `app/shared/messaging/servicebus.py`, `app/worker.py`
- Test: `tests/shared/test_servicebus_publisher.py`

- [ ] **Step 1: Write the failing test (unit, mocked SDK)**

`tests/shared/test_servicebus_publisher.py`:

```python
import json
from unittest.mock import AsyncMock, MagicMock, patch

from app.shared.messaging.servicebus import ServiceBusPublisher


async def test_publish_sends_json_message():
    with patch("app.shared.messaging.servicebus.ServiceBusClient") as client_cls:
        sender = AsyncMock()
        sender.__aenter__ = AsyncMock(return_value=sender)
        sender.__aexit__ = AsyncMock(return_value=False)
        client = MagicMock()
        client.get_queue_sender.return_value = sender
        client_cls.from_connection_string.return_value = client

        publisher = ServiceBusPublisher("Endpoint=sb://fake/", "webhook-events")
        await publisher.publish({"connection_id": "c1"})

        sender.send_messages.assert_awaited_once()
        sent = sender.send_messages.await_args.args[0]
        assert json.loads(str(sent)) == {"connection_id": "c1"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shared/test_servicebus_publisher.py -v`
Expected: FAIL — module not found.

- [ ] **Step 3: Write implementation**

`app/shared/messaging/servicebus.py`:

```python
import json

from azure.servicebus import ServiceBusMessage
from azure.servicebus.aio import ServiceBusClient


class ServiceBusPublisher:
    def __init__(self, connection_string: str, queue_name: str):
        self._client = ServiceBusClient.from_connection_string(connection_string)
        self._queue_name = queue_name

    async def publish(self, message: dict) -> None:
        sender = self._client.get_queue_sender(self._queue_name)
        async with sender:
            await sender.send_messages(ServiceBusMessage(json.dumps(message)))
```

`app/worker.py`:

```python
"""Production webhook-forwarding worker. Consumes the ASB queue; relies on
ASB max delivery count (set to 10 on the queue) + native DLQ for retries.
Run: python -m app.worker"""

import asyncio
import json

import structlog
from azure.servicebus.aio import ServiceBusClient

from app.features.webhooks.forward import forward_webhook
from app.shared.config import get_settings
from app.shared.database import get_session_factory
from app.shared.logging import configure_logging

log = structlog.get_logger()


async def main() -> None:
    configure_logging()
    settings = get_settings()
    session_factory = get_session_factory()
    client = ServiceBusClient.from_connection_string(
        settings.service_bus_connection_string
    )
    async with client:
        receiver = client.get_queue_receiver(queue_name=settings.service_bus_queue_name)
        async with receiver:
            log.info("worker_started", queue=settings.service_bus_queue_name)
            async for msg in receiver:
                try:
                    message = json.loads(str(msg))
                    async with session_factory() as session:
                        await forward_webhook(message, session)
                    await receiver.complete_message(msg)
                except Exception:
                    log.exception("worker_message_failed")
                    await receiver.abandon_message(msg)  # redeliver; DLQ after max deliveries


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shared/test_servicebus_publisher.py -v`
Expected: PASS. Worker entrypoint smoke check: `uv run python -c "import app.worker"` — imports cleanly.

- [ ] **Step 5: Commit**

```bash
git add app/shared/messaging/servicebus.py app/worker.py tests/shared/test_servicebus_publisher.py
git commit -m "feat: Azure Service Bus publisher and worker entrypoint"
```

---

### Task 19: Dockerfile + podman compose

**Files:**
- Create: `Dockerfile`, `podman-compose.yml`, `.dockerignore`

- [ ] **Step 1: Write Dockerfile**

`Dockerfile`:

```dockerfile
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim AS builder
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

FROM python:3.14-slim
WORKDIR /app
COPY --from=builder /app /app
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

`.dockerignore`:

```
.git
.venv
__pycache__
tests
docs
.env
```

- [ ] **Step 2: Write compose file**

`podman-compose.yml`:

```yaml
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_DB: unifiedapi
      POSTGRES_USER: user
      POSTGRES_PASSWORD: pass
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      DATABASE_URL: postgresql+asyncpg://user:pass@db:5432/unifiedapi
      QUEUE_BACKEND: memory
      ENCRYPTION_KEY: ${ENCRYPTION_KEY}
      BASE_URL: http://localhost:8000
    depends_on:
      - db
volumes:
  pgdata:
```

No `redis` and no `worker` service — the in-memory consumer runs inside the API process locally.

- [ ] **Step 3: Verify build and boot**

Run:
```bash
podman compose -f podman-compose.yml build
ENCRYPTION_KEY=$(uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())") podman compose -f podman-compose.yml up -d
sleep 5 && curl -s http://localhost:8000/health
```
Expected: `{"status":"ok"}`. Then `podman compose -f podman-compose.yml down`.

- [ ] **Step 4: Commit**

```bash
git add Dockerfile .dockerignore podman-compose.yml
git commit -m "feat: Dockerfile and podman compose for local development"
```

---

### Task 20: GitHub Actions CI + CD

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/workflows/cd.yml`

- [ ] **Step 1: Write CI workflow**

`.github/workflows/ci.yml`:

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [main]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:17
        env:
          POSTGRES_DB: unifiedapi
          POSTGRES_USER: user
          POSTGRES_PASSWORD: pass
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -U user"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
        with:
          python-version: "3.14"
      - run: uv sync
      - run: uv run ruff check .
      - run: uv run pytest -v
        env:
          DATABASE_URL: postgresql+asyncpg://user:pass@localhost:5432/unifiedapi
```

- [ ] **Step 2: Write CD workflow**

`.github/workflows/cd.yml` (requires repo secrets: `ACR_LOGIN_SERVER`, `ACR_USERNAME`, `ACR_PASSWORD`, `AZURE_CREDENTIALS`, `PROD_DATABASE_URL`):

```yaml
name: CD
on:
  push:
    branches: [main]
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ${{ secrets.ACR_LOGIN_SERVER }}
          username: ${{ secrets.ACR_USERNAME }}
          password: ${{ secrets.ACR_PASSWORD }}
      - uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          tags: ${{ secrets.ACR_LOGIN_SERVER }}/unified-api:${{ github.sha }}
      - uses: astral-sh/setup-uv@v5
        with:
          python-version: "3.14"
      - name: Run migrations
        run: |
          uv sync
          uv run alembic upgrade head
        env:
          DATABASE_URL: ${{ secrets.PROD_DATABASE_URL }}
          ENCRYPTION_KEY: unused-for-migrations-but-required-by-settings
      - uses: azure/login@v2
        with:
          creds: ${{ secrets.AZURE_CREDENTIALS }}
      - name: Deploy API app
        uses: azure/webapps-deploy@v3
        with:
          app-name: unified-api
          images: ${{ secrets.ACR_LOGIN_SERVER }}/unified-api:${{ github.sha }}
      - name: Deploy worker app
        uses: azure/webapps-deploy@v3
        with:
          app-name: unified-api-worker
          images: ${{ secrets.ACR_LOGIN_SERVER }}/unified-api:${{ github.sha }}
```

Azure-side prerequisites (manual, documented here, not automated by this plan): ASB namespace + queue `webhook-events` with max delivery count 10; two App Services (`unified-api` runs the image CMD; `unified-api-worker` overrides startup command to `python -m app.worker`); App Service settings carry `DATABASE_URL`, `QUEUE_BACKEND=servicebus`, `SERVICE_BUS_CONNECTION_STRING`, `ENCRYPTION_KEY`, `BASE_URL`.

- [ ] **Step 3: Verify CI passes**

Push branch, open PR (or push to main if working directly).
Run: `gh run watch` (or check Actions tab)
Expected: CI green — ruff + full pytest suite against service-container postgres.

- [ ] **Step 4: Commit**

```bash
git add .github
git commit -m "ci: GitHub Actions CI (ruff + pytest) and CD (ACR build, migrate, App Service deploy)"
```

---

### Task 21: Final verification

- [ ] **Step 1: Full test suite**

Run: `uv run pytest -v`
Expected: all tests pass.

- [ ] **Step 2: Lint**

Run: `uv run ruff check .`
Expected: no errors.

- [ ] **Step 3: Manual smoke via compose**

```bash
ENCRYPTION_KEY=$(uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())") podman compose -f podman-compose.yml up -d
curl -s -X POST http://localhost:8000/v1/apps -H 'content-type: application/json' \
  -d '{"name":"Smoke","provider":"hubspot","client_id":"cid","client_secret":"cs","scopes":["crm.objects.contacts.read"]}'
```
Expected: 201 with `app_id` + `api_key`. Then request `/v1/apps/{app_id}/auth-url?external_user_id=u1` with the key — returns a HubSpot authorize URL.

- [ ] **Step 4: Commit any fixes, then done**

```bash
git status  # clean tree expected
```

Follow-up plans (not this plan): Google/Microsoft/Adobe provider adapters; webhook payload normalization; rate limiting.
