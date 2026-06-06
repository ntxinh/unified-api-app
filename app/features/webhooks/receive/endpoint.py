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
