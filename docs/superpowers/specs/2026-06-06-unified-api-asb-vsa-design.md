# Unified API — ASB Migration + VSA Restructure Design

**Date:** 2026-06-06
**Status:** Approved
**Scope:** Revision of `PLAN.md` — replace Redis/Arq with Azure Service Bus, restructure to Vertical Slice Architecture, and reconcile all stack-line drift.

## Context

`PLAN.md` declared Azure Service Bus, VSA, CQRS, and the Mediator pattern in its stack line, but the body contradicted it: the worker used Arq (Redis-only), the project structure was classic layered (`models/`, `schemas/`, `api/`, `services/`), rate limiting used a Redis backend, and the compose file ran a `redis:` service. Other declared tools (uv, mise, structlog, authlib, API versioning, Python 3.14, GitHub Actions, Azure App Service) were never covered in the body.

## Decisions

### 1. Messaging: Azure Service Bus, native SDK

- **Out:** Redis, Arq, slowapi Redis backend, `redis:` compose service.
- **In:** `azure-servicebus` async SDK. No task framework (Celery/kombu rejected: heavier, sync-first, ASB transport less battle-tested).
- **Queue abstraction:** `QueuePublisher` / `QueueConsumer` protocols in `app/shared/messaging/` with two implementations:
  - `AzureServiceBus*` — production. Single queue `webhook-events`. Retries via ASB max delivery count (10); failures auto-route to the native dead-letter queue. No hand-rolled retry logic.
  - `InMemoryQueue` — local dev and tests, backed by `asyncio.Queue`.
- **Worker:** plain async receiver loop — `receive_messages` → `forward_webhook` → `complete_message`; on failure `abandon_message` (ASB redelivers); delivery count exhausted → DLQ.
- **Local dev:** in-memory queue is single-process, so local mode runs the worker as a background asyncio task inside the API process (started in FastAPI lifespan). Production runs a separate worker process. Selected by `QUEUE_BACKEND=memory|servicebus`.
- **Message shape (both backends):** JSON `{connection_id, payload, headers, received_at, provider}`.
- **Rate limiting:** slowapi with in-memory storage. Known caveat: per-instance only; revisit if multi-instance shared limits are required.

### 2. Structure: Vertical Slice Architecture + light mediator

```
app/
  features/
    apps/         register_app/, get_app/
    oauth/        get_auth_url/, callback/
    connections/  get_token/, refresh_token/, delete_connection/, list_connections/
    webhooks/     receive/
  shared/         config.py, database.py, mediator.py, encryption.py, state.py
    messaging/    # QueuePublisher/Consumer protocols + ASB + in-memory impls
    providers/    # hubspot.py, google.py, microsoft.py, adobe.py
  models/         # shared SQLAlchemy models
  worker.py       # ASB consumer entrypoint
  main.py
```

- Each slice directory contains `endpoint.py`, `command.py` or `query.py` (message + handler), `schemas.py`.
- **Mediator:** in-house dispatcher (~50 lines). `Command`/`Query` dataclasses, handler registry, `mediator.send()` injected via FastAPI `Depends`. No pipeline behaviors for MVP. Full mediator libraries (mediatr-py, didiator) rejected: small/unmaintained ecosystem.
- **Models stay shared** (not per-slice): single shared database; per-slice models would force cross-slice imports.
- **Providers are adapters** in `shared/providers/`, one file per provider implementing a single protocol: `build_auth_url`, `exchange_code`, `refresh`, `verify_webhook`, `subscribe`. Slices stay provider-agnostic.
- `get_token` is a query with a documented side effect (auto-refresh) — accepted CQRS exception.

### 3. Stack reconciliation

| Item | Resolution |
|---|---|
| Python | 3.14 everywhere (Dockerfile, CI, `requires-python`) |
| Packaging | uv + `pyproject.toml`; drop `requirements.txt`; mise pins tool versions |
| Logging | structlog only; loguru dropped |
| OAuth client | authlib `AsyncOAuth2Client` for all four providers; `google-auth` and `msal` dropped (plain OAuth2 refresh suffices) |
| API versioning | `/v1` prefix on all routes |
| Multi-tenancy | `apps` row = tenant; API-key scoping; single shared DB (unchanged, now explicit) |
| Compose | `podman-compose.yml`: db + api only (no redis, no ASB emulator) |
| Deploy | Azure App Service Linux ×2 (api web app + worker) + ASB namespace/queue |
| CI | GitHub Actions: ruff + pytest + image build/push + deploy |
| dotenv | `pydantic-settings` reads `.env`; separate `python-dotenv` dropped |

## Unchanged

DB schema (apps, external_users, connections, webhook_subscriptions), Fernet encryption, popup OAuth flow with signed state + postMessage, webhook verification per provider, endpoint surface — all preserved, relocated into slices.

## Alternatives considered

- **Celery + kombu ASB transport** — rejected (weight, sync-first, transport maturity).
- **Hybrid Redis for jobs + ASB for relay** — rejected (goal is removing Redis).
- **ASB emulator in compose** — rejected by user in favor of in-memory fake (lighter local setup; accepts that local does not exercise real broker semantics).
- **Real dev ASB namespace** — rejected (Azure dependency for local dev).
