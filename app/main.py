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
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
