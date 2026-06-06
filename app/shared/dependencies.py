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
