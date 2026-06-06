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
