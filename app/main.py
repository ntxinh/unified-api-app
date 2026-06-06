from fastapi import APIRouter, FastAPI

from app.shared.logging import configure_logging


def create_v1_router() -> APIRouter:
    from app.features.apps.register_app.endpoint import router as register_app_router
    from app.features.apps.get_app.endpoint import router as get_app_router

    router = APIRouter(prefix="/v1")
    router.include_router(register_app_router)
    router.include_router(get_app_router)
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
