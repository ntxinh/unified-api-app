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
