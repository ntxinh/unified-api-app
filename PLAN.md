Here's a **full implementation plan** for the Unified API (token vault + webhook relay) with popup-based OAuth.

Tech stack: Python 3.14, FastAPI, uv, mise, structlog, multi-tenancy, single shared database, Alembic, GitHub Actions, Pydantic, SQLAlchemy, OpenAPI, authlib, httpx, podman compose, API versioning, PostgreSQL, Azure Service Bus, Azure App Service Linux, clean REST API, vertical slice architecture, CQRS, Mediator pattern.

---

## 1. Project Overview & Architecture

**Goal:** A service that:

- Allows client apps to register provider credentials (HubSpot, Gmail, Outlook (Microsoft Graph API), Adobe Sign).
- Exposes an OAuth flow (popup-based) for end-users to connect their accounts.
- Stores encrypted access/refresh tokens.
- Delivers tokens via API so the client app can call providers directly.
- Relays verified webhooks from providers to client-configured URLs via a queue.

**High-level components:**

```
Client App (frontend/backend)
   │
   ├── Opens popup to /auth-url → OAuth dance → Success page (postMessage)
   ├── GET /v1/connections/{id}/token → tokens
   └── Webhook URL ← Worker delivers events

Unified API (FastAPI)
   ├── REST API (/v1, vertical slices)
   ├── PostgreSQL (apps, users, connections, webhook_subscriptions)
   ├── Azure Service Bus (queue: webhook-events, native DLQ)
   └── Worker (azure-servicebus async consumer)
```

**No data proxying** – the client app uses tokens directly.

**Multi-tenancy:** single shared database; each row in `apps` is a tenant. Every API-key-authenticated request is scoped to its `app_id`; all queries filter by it.

---

## 2. Technology Stack

| Layer | Tool / Library |
|-------|----------------|
| Web framework | FastAPI (async) |
| Database | PostgreSQL (async with `asyncpg` driver) |
| ORM | SQLAlchemy 2.0 (async) + Alembic for migrations |
| Token encryption | `cryptography.fernet` |
| OAuth client | `authlib` (`AsyncOAuth2Client`) for all providers |
| HTTP client | `httpx` |
| State signing | `itsdangerous` |
| Queue | Azure Service Bus (`azure-servicebus` async SDK) |
| Background worker | Plain async ASB receiver loop (no task framework) |
| Webhook verification | Provider-specific crypto (JWT, HMAC) |
| Configuration | `pydantic-settings` (reads `.env`) |
| Logging | `structlog` (JSON output) |
| Packaging / tooling | `uv` + `pyproject.toml`, `mise` for tool version pinning |
| Lint / format | `ruff` |
| Testing | `pytest`, `httpx.AsyncClient`, `respx` |
| CI/CD | GitHub Actions |
| Hosting | Azure App Service Linux (api + worker), Azure Service Bus namespace |

Note: no Redis anywhere. Token refresh for Google/Microsoft uses plain OAuth2 `refresh_token` grant via authlib — `google-auth` and `msal` are not needed.

---

## 3. Project Setup & Configuration

**Project structure (Vertical Slice Architecture):**

```
unified_api/
├── app/
│   ├── __init__.py
│   ├── main.py                       # FastAPI app factory, /v1 router, lifespan
│   ├── worker.py                     # ASB consumer entrypoint (prod worker process)
│   ├── features/
│   │   ├── apps/
│   │   │   ├── register_app/         # endpoint.py, command.py, schemas.py
│   │   │   └── get_app/              # endpoint.py, query.py, schemas.py
│   │   ├── oauth/
│   │   │   ├── get_auth_url/         # query
│   │   │   └── callback/             # command: exchange code, upsert connection,
│   │   │                             #   subscribe webhook, render success page
│   │   ├── connections/
│   │   │   ├── get_token/            # query (auto-refresh side effect, documented)
│   │   │   ├── refresh_token/        # command
│   │   │   ├── delete_connection/    # command (revoke + delete)
│   │   │   └── list_connections/     # query
│   │   └── webhooks/
│   │       ├── receive/              # command: verify signature, enqueue, 200
│   │       └── forward.py            # forwarding logic shared by worker + in-process consumer
│   ├── shared/
│   │   ├── config.py                 # pydantic-settings
│   │   ├── database.py               # async engine, session
│   │   ├── mediator.py               # in-house Command/Query dispatcher (~50 lines)
│   │   ├── encryption.py             # Fernet wrapper
│   │   ├── state.py                  # itsdangerous state signing
│   │   ├── messaging/
│   │   │   ├── protocols.py          # QueuePublisher / QueueConsumer
│   │   │   ├── servicebus.py         # ASB implementation
│   │   │   └── memory.py             # asyncio.Queue implementation (local/tests)
│   │   └── providers/
│   │       ├── base.py               # Provider protocol: build_auth_url,
│   │       │                         #   exchange_code, refresh, verify_webhook, subscribe
│   │       ├── hubspot.py
│   │       ├── google.py
│   │       ├── microsoft.py
│   │       └── adobe.py
│   └── models/                       # shared SQLAlchemy models (single shared DB)
│       ├── base.py
│       ├── app.py
│       ├── external_user.py
│       ├── connection.py
│       └── webhook_subscription.py
├── migrations/                       # Alembic
├── tests/
├── podman-compose.yml
├── Dockerfile
├── pyproject.toml                    # uv-managed; requires-python = ">=3.14"
├── .mise.toml                        # pins python 3.14, uv
└── .env.example
```

**Slice anatomy:** each use-case directory holds `endpoint.py` (route, thin), `command.py` or `query.py` (message dataclass + handler), `schemas.py` (Pydantic request/response). Endpoints call `mediator.send(command)`; handlers contain the logic and use shared services (DB, encryption, providers, messaging).

**Mediator (`shared/mediator.py`):** small in-house dispatcher — a registry mapping message type → handler, resolved through FastAPI `Depends`. CQRS is a naming convention (`*Command` mutates, `*Query` reads); no pipeline behaviors for MVP. Exception: `get_token` is a query with a documented auto-refresh side effect.

**Models stay shared, not per-slice:** single shared database; slices share tables, so per-slice models would only force cross-slice imports.

**Environment variables** (via `.env`):

```
DATABASE_URL=postgresql+asyncpg://user:pass@db:5432/unifiedapi
QUEUE_BACKEND=memory            # memory | servicebus
SERVICE_BUS_CONNECTION_STRING=  # required when QUEUE_BACKEND=servicebus
SERVICE_BUS_QUEUE_NAME=webhook-events
ENCRYPTION_KEY=your-fernet-key-base64
API_KEY_HEADER=X-Api-Key
```

**`shared/config.py` (pydantic-settings):**

```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    queue_backend: str = "memory"  # "memory" | "servicebus"
    service_bus_connection_string: str = ""
    service_bus_queue_name: str = "webhook-events"
    encryption_key: str  # base64-encoded 32-byte key
    api_key_header: str = "X-Api-Key"
    app_env: str = "development"
```

---

## 4. Database Schema & Models

### `apps` table

Stores client app's provider credentials and configuration. One row = one tenant.

```python
# models/app.py
from sqlalchemy import Column, String, Enum, Text, ARRAY, Boolean
from sqlalchemy.dialects.postgresql import UUID
import uuid

class App(Base):
    __tablename__ = "apps"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    provider = Column(Enum("hubspot","gmail","microsoft_graph","adobe_sign"), nullable=False)
    client_id = Column(Text, nullable=False)          # encrypted at rest
    client_secret = Column(Text, nullable=False)      # encrypted at rest
    scopes = Column(ARRAY(String), nullable=False)
    redirect_uri = Column(String)                     # client app's frontend redirect (optional with popup)
    webhook_url = Column(String)                      # where to forward webhooks
    allowed_origins = Column(ARRAY(String))           # e.g., ["https://client.com"]
    api_key = Column(String, unique=True, index=True) # API key for the client app to call our API
    is_active = Column(Boolean, default=True)
    created_at = Column(Timestamp, server_default=func.now())
    updated_at = Column(Timestamp, server_default=func.now(), onupdate=func.now())
```

Client secret and client ID are **encrypted** using Fernet. We encrypt at the application level, not in DB.

### `external_users` table

Maps an end-user in the client app to our internal ID.

```python
class ExternalUser(Base):
    __tablename__ = "external_users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    app_id = Column(ForeignKey("apps.id"), nullable=False)
    external_id = Column(String, nullable=False)  # e.g., "user-123"
    created_at = Column(Timestamp, server_default=func.now())
    __table_args__ = (UniqueConstraint("app_id", "external_id"),)
```

### `connections` table

An OAuth-granted link between an external user and a provider account.

```python
class Connection(Base):
    __tablename__ = "connections"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(ForeignKey("external_users.id"), nullable=False)
    app_id = Column(ForeignKey("apps.id"), nullable=False)
    provider = Column(Enum(...), nullable=False)
    access_token = Column(Text, nullable=False)       # encrypted
    refresh_token = Column(Text)                      # encrypted, nullable
    token_expires_at = Column(Timestamp(timezone=True))
    scope = Column(ARRAY(String))
    provider_user_id = Column(String)                 # e.g., Google sub, HubSpot contact id
    webhook_subscription_id = Column(String)          # provider's webhook ID if auto-subscribed
    created_at = Column(Timestamp, server_default=func.now())
    updated_at = Column(Timestamp, ...)
```

### `webhook_subscriptions` table

Maps a provider's subscription ID back to a connection, so inbound webhooks can be routed.

```python
class WebhookSubscription(Base):
    __tablename__ = "webhook_subscriptions"
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    connection_id = Column(ForeignKey("connections.id"), nullable=False)
    provider_subscription_id = Column(String, unique=True, index=True)
    provider = Column(Enum(...))
    created_at = Column(Timestamp, server_default=func.now())
```

**Encryption** is done in the handler/shared layer. Fernet returns bytes; store as base64 text.

---

## 5. Encryption & Security

**`shared/encryption.py`:**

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

- Master key from `ENCRYPTION_KEY` environment (generate with `Fernet.generate_key()`).
- Encrypt all `access_token`, `refresh_token`, `client_secret`, `client_id` before writing to DB.
- Decrypt on read when needed.

**State signing** (for OAuth anti-CSRF), `shared/state.py`:

```python
from itsdangerous import URLSafeTimedSerializer

def get_state_signer(secret: str):
    return URLSafeTimedSerializer(secret)
```

The state will be a signed dictionary containing `app_id`, `external_user_id`, `nonce`. We use a separate secret (can be derived from encryption key).

---

## 6. OAuth Flow Implementation (Popup-Based)

All OAuth client operations (authorization URL, code exchange, refresh) go through **authlib's `AsyncOAuth2Client`**, configured per provider by the adapter in `shared/providers/`. Slices never talk to provider endpoints directly.

### 6.1 Register a Client App

**`POST /v1/apps`** → slice `features/apps/register_app/`
Body: `name`, `provider`, `client_id`, `client_secret`, `scopes`, `webhook_url`, `allowed_origins` (list of origins for postMessage).
The handler encrypts the secrets, generates an `api_key` (e.g., UUID), and stores the app. Returns `app_id` and `api_key`.

### 6.2 Initiate OAuth (Open Popup)

**`GET /v1/apps/{app_id}/auth-url`** → slice `features/oauth/get_auth_url/`
Query params: `external_user_id` (required).

Steps:

- Look up the app by id.
- Verify app is active.
- Ensure the `external_user_id` exists in `external_users` table (or create it).
- Generate a signed state (serialized JSON with `app_id`, `external_user_id`, `nonce`, expiration ~10min).
- Build the provider's authorization URL via the provider adapter (authlib `create_authorization_url`).
  - For HubSpot: `https://app.hubspot.com/oauth/authorize?client_id=...&redirect_uri=https://unified.example.com/v1/oauth/callback&scope=...&state=<signed_state>`
  - The `redirect_uri` must be your Unified API's callback endpoint (same for all providers).
- Return the URL as JSON: `{ "auth_url": "..." }`.

**Note:** The client opens a popup with that URL, which starts the OAuth.

### 6.3 OAuth Callback

**`GET /v1/oauth/callback`** → slice `features/oauth/callback/`
Query params: `code`, `state`, `error` (if denied).

- If `error`, render an error page with a `postMessage` containing error type, and auto-close.
- Otherwise, verify `state` signature (with `itsdangerous`).
- Extract `app_id`, `external_user_id`.
- Load the app, decrypt `client_secret`.
- Exchange `code` for tokens via the provider adapter (authlib `fetch_token`).
- The provider returns `access_token`, `refresh_token` (if applicable), `expires_in`, `scope`.
- Optionally fetch `provider_user_id` (e.g., Google's `userinfo` endpoint, HubSpot's token info).
- Encrypt tokens.
- Upsert a `connection` record: match on `app_id` + `user_id`; one connection per user-app pair for MVP.
- If the app has `webhook_url` and the provider supports server-side webhook subscription, subscribe now using the access token (provider adapter `subscribe`). Store the subscription ID in `webhook_subscriptions`.
- **Render a success HTML page** (Jinja2 template) with embedded JavaScript that:
  - Gets the `connection_id`.
  - Gets the `allowed_origins` from the app record.
  - Calls `window.opener.postMessage({ type: 'OAUTH_SUCCESS', connection_id: '...' }, targetOrigin)`.
  - Displays a "Connected" message and counts down 5 seconds, then calls `window.close()`.

**Template (`success.html`):**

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
      // Try posting to each allowed origin
      allowedOrigins.forEach(origin => {
        window.opener.postMessage({ type: 'OAUTH_SUCCESS', connection_id: connectionId }, origin);
      });
    }
    setTimeout(() => window.close(), 5000);
  </script>
</body>
</html>
```

**Security:** Validate `allowed_origins` stored are fully qualified URLs (scheme + hostname) and not wildcards.

### 6.4 Error Handling

Render a similar error page that does `postMessage({ type: 'OAUTH_ERROR', error: 'access_denied' })`.

---

## 7. Token Management

### 7.1 Token Retrieval

**`GET /v1/connections/{connection_id}/token`** → slice `features/connections/get_token/`
Requires API key authentication (client app backend calls this).
The API key must match the `app_id` that owns the connection.

- Fetch connection with eager loading of app.
- Decrypt `access_token` and `refresh_token`.
- Check token expiration. If `expires_at` is in the past (or within 5 minutes) and a `refresh_token` exists, perform a refresh:
  - Provider adapter `refresh` — authlib `refresh_token` grant against the provider's token endpoint.
  - Decrypt app's `client_secret` for the refresh call.
  - Update connection with new tokens (re-encrypt).
  - Return the fresh tokens.
- If refresh fails or not supported, return current tokens (client can handle expiry).
- Response includes `access_token`, `refresh_token` (if available), `expires_at`, `provider`, `scope`.

**Provider token endpoints (all via authlib `refresh_token` grant):**

| Provider | Token endpoint |
|----------|----------------|
| HubSpot | `POST https://api.hubapi.com/oauth/v1/token` |
| Gmail | `POST https://oauth2.googleapis.com/token` |
| Microsoft Graph | `POST https://login.microsoftonline.com/common/oauth2/v2.0/token` |
| Adobe Sign | `POST /oauth/v2/refresh` |

Each provider adapter implements the shared `Provider` protocol; no provider-specific SDKs.

### 7.2 Force Refresh

**`POST /v1/connections/{connection_id}/refresh`** → slice `features/connections/refresh_token/`
Same logic as auto-refresh but explicit. Returns updated tokens.

---

## 8. Webhook Bridge

### 8.1 Receiving Webhooks

**`POST /v1/webhooks/{provider}`** → slice `features/webhooks/receive/`
This endpoint is registered with each provider (e.g., HubSpot's webhook URL points to `https://unified.example.com/v1/webhooks/hubspot`).

Routing inbound events to the right connection:

- In the OAuth callback, after creating the connection, auto-subscribe to webhooks for that connection (provider adapter `subscribe`). Gmail requires Cloud Pub/Sub and is handled case by case.
- Each subscription's provider ID is stored in `webhook_subscriptions` with its `connection_id`.
- When a webhook arrives, extract the subscription ID from the payload (e.g., Microsoft Graph includes `subscriptionId`; HubSpot includes `subscriptionId`/`portalId`), look up `webhook_subscriptions` by `provider_subscription_id`, then load the connection and app, and enqueue the forwarding job.

### 8.2 Webhook Verification

Each provider signs their webhooks:

- **HubSpot**: `X-HubSpot-Signature` header; validate using client secret (from app). Use HMAC-SHA256.
- **Gmail Pub/Sub**: Push payload has a JWT token; verify against Google's public certs and match audience/email.
- **Microsoft Graph**: Validate `clientState` (a secret we pass during subscription creation); handle `validationToken` on initial subscription.
- **Adobe Sign**: HMAC signature based on `X-AdobeSign-ClientId` header and shared secret.

Verification lives in each provider adapter (`verify_webhook`). If verification fails, return 401.

### 8.3 Queuing and Forwarding

After verification, we must respond quickly to the provider (within their timeout, often seconds). So we:

- Publish a message to the queue via `QueuePublisher` (Azure Service Bus in prod, in-memory locally).
- Return 200 OK to provider.

**Message shape (JSON, identical on both backends):**

```json
{
  "connection_id": "...",
  "provider": "hubspot",
  "payload": { ... },
  "headers": { ... },
  "received_at": "2026-06-06T12:00:00Z"
}
```

The worker's `forward_webhook` function:

- Load app and connection.
- Extract the app's `webhook_url`.
- Perform an HTTP POST (with `httpx`) to that URL, including the raw payload (or a normalized version) and headers.
- On non-2xx or exception, **abandon** the message — Azure Service Bus redelivers it (delivery count increments).
- After max delivery count (10), ASB automatically moves the message to the **native dead-letter queue** for manual inspection. No hand-rolled retry or DLQ code.

---

## 9. API Endpoints Summary

All routes under `/v1`.

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/v1/apps` | None (or admin) | Register a new client app, returns `app_id` and `api_key` |
| `GET`  | `/v1/apps/{app_id}` | API key | Get app details (no secrets) |
| `GET`  | `/v1/apps/{app_id}/auth-url?external_user_id=...` | API key | Get authorization URL for popup |
| `GET`  | `/v1/oauth/callback` | None | OAuth callback from provider, renders success/error page |
| `GET`  | `/v1/connections/{connection_id}/token` | API key | Retrieve decrypted tokens (auto-refresh if needed) |
| `POST` | `/v1/connections/{connection_id}/refresh` | API key | Force token refresh |
| `DELETE` | `/v1/connections/{connection_id}` | API key | Revoke tokens and delete connection |
| `GET`  | `/v1/external_users/{external_user_id}/connections` | API key | List connections for an external user |
| `POST` | `/v1/webhooks/{provider}` | None | Receive webhooks (public, signature-verified) |

**Authentication:** All endpoints except `/v1/oauth/callback` and `/v1/webhooks/{provider}` require an API key. The client app sends it in `X-Api-Key` header. We validate it against `apps.api_key` and inject the `app_id` into the request context (tenant scoping).

---

## 10. Background Worker (Azure Service Bus Consumer)

No task framework. The worker is a plain async receiver loop over the `webhook-events` queue.

**`app/worker.py`** (production entrypoint):

```python
import asyncio
import json
from azure.servicebus.aio import ServiceBusClient
from app.shared.config import settings
from app.features.webhooks.forward import forward_webhook  # shared forwarding logic

async def main():
    client = ServiceBusClient.from_connection_string(settings.service_bus_connection_string)
    async with client:
        receiver = client.get_queue_receiver(queue_name=settings.service_bus_queue_name)
        async with receiver:
            async for msg in receiver:
                try:
                    await forward_webhook(json.loads(str(msg)))
                    await receiver.complete_message(msg)
                except Exception:
                    await receiver.abandon_message(msg)  # ASB redelivers; DLQ after max deliveries

if __name__ == "__main__":
    asyncio.run(main())
```

**Queue abstraction (`shared/messaging/`):**

- `protocols.py` — `QueuePublisher.publish(message: dict)` / `QueueConsumer` protocols.
- `servicebus.py` — ASB implementation (used when `QUEUE_BACKEND=servicebus`).
- `memory.py` — `asyncio.Queue` implementation (used when `QUEUE_BACKEND=memory`).

**Local dev mode:** with `QUEUE_BACKEND=memory`, the queue is in-process, so the API process starts the consumer as a background asyncio task in the FastAPI lifespan. Production runs `worker.py` as a separate process against real ASB. Caveat (accepted): local mode does not exercise real broker semantics (redelivery, DLQ); those paths are covered by tests against the abstraction and verified in a staging ASB namespace.

**Token refresh** could also be scheduled periodically (e.g., refresh tokens that expire within 1 hour) to improve latency, but it's not required for MVP.

---

## 11. Testing & Development

- Use **pytest** with `httpx.AsyncClient` for API tests.
- Mock provider endpoints (token exchange, refresh) using `respx`.
- Test OAuth flow: simulate popup by programmatically calling auth-url and callback with a fake code.
- Test webhook verification and forwarding end-to-end with the in-memory queue and a local webhook listener.
- Handlers are tested directly (construct command, call handler) — VSA makes slices independently testable.
- Use **podman compose** to spin up PostgreSQL and the API for local development (`QUEUE_BACKEND=memory`; no broker container needed).
- `uv sync` installs dependencies; `mise install` pins Python 3.14 and uv.

---

## 12. Deployment

### Local (podman compose)

**`podman-compose.yml`:**

```yaml
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_DB: unifiedapi
      POSTGRES_USER: user
      POSTGRES_PASSWORD: pass
    volumes:
      - pgdata:/var/lib/postgresql/data
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      DATABASE_URL: postgresql+asyncpg://user:pass@db:5432/unifiedapi
      QUEUE_BACKEND: memory
      ENCRYPTION_KEY: <generated>
    depends_on:
      - db
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000
volumes:
  pgdata:
```

No `redis` and no `worker` service locally — the in-memory consumer runs inside the API process.

**Dockerfile:** multi-stage, Python **3.14** slim, `uv` for dependency install.

### Azure (production)

- **Azure Service Bus namespace** with queue `webhook-events` (max delivery count 10, native DLQ).
- **Azure App Service Linux ×2** (container deploys from the same image):
  - `api` — runs uvicorn, `QUEUE_BACKEND=servicebus`.
  - `worker` — runs `python -m app.worker`.
- **PostgreSQL** — Azure Database for PostgreSQL Flexible Server.
- Secrets (`ENCRYPTION_KEY`, ASB connection string, DB URL) via App Service settings (or Key Vault references).

### CI/CD (GitHub Actions)

1. **CI** (on PR): `ruff check`, `pytest` (in-memory queue, postgres service container).
2. **CD** (on main): build image, push to registry, run Alembic migrations, deploy to both App Services.

---

## 13. Additional Considerations

- **Rate limiting:** `slowapi` with in-memory storage to limit token retrieval per app. Caveat: per-instance only; if multi-instance shared limits become necessary, add a shared store then (not Redis-dependent today).
- **Logging:** `structlog` JSON logs for token operations and webhook delivery (no tokens/secrets in logs).
- **Monitoring:** Expose `/health` endpoint; monitor ASB queue depth and DLQ length (Azure Monitor).
- **Token revocation:** On connection deletion, call provider's revoke endpoint if available.
- **Multi-account per user:** Later allow multiple connections per user-app pair by storing a `connection_name` and using unique constraint on `(user_id, app_id, connection_name)`.
- **Webhook normalization:** Optional transformation layer to standardize event shapes before forwarding (e.g., convert HubSpot contact creation to a generic `contact.created` event).

---

## Next Steps (Recommended Order of Implementation)

1. **Project skeleton**: pyproject (uv), mise, FastAPI app factory, VSA folders, mediator, config, structlog.
2. **Models, migrations, encryption utilities.**
3. **`POST /v1/apps`** slice and API-key auth dependency.
4. **OAuth flow for one provider (HubSpot)** — provider adapter + `get_auth_url` + `callback` slices, success page.
5. **`get_token` slice** with refresh logic via authlib.
6. **Webhook `receive` slice** — verification + `QueuePublisher` (in-memory) for that provider.
7. **Worker** — forwarding logic + in-process consumer (local) + `worker.py` (ASB).
8. **Add remaining providers** following the adapter protocol.
9. **Testing and hardening** (error cases, token rotation, security).
10. **Podman compose, Dockerfile, GitHub Actions, App Service + ASB provisioning.**

This plan gives you a complete roadmap.
