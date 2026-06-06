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
