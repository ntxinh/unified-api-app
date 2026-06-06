from fastapi import APIRouter, FastAPI

from app.shared.logging import configure_logging


def create_v1_router() -> APIRouter:
    from app.features.apps.register_app.endpoint import router as register_app_router
    from app.features.apps.get_app.endpoint import router as get_app_router
    from app.features.oauth.get_auth_url.endpoint import router as auth_url_router
    from app.features.oauth.callback.endpoint import router as callback_router
    from app.features.connections.get_token.endpoint import router as get_token_router
    from app.features.connections.refresh_token.endpoint import router as refresh_router
    from app.features.connections.delete_connection.endpoint import router as delete_router
    from app.features.connections.list_connections.endpoint import router as list_router
    from app.features.webhooks.receive.endpoint import router as webhooks_router

    router = APIRouter(prefix="/v1")
    router.include_router(register_app_router)
    router.include_router(get_app_router)
    router.include_router(auth_url_router)
    router.include_router(callback_router)
    router.include_router(get_token_router)
    router.include_router(refresh_router)
    router.include_router(delete_router)
    router.include_router(list_router)
    router.include_router(webhooks_router)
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
