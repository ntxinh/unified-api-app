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
