from fastapi import APIRouter

from limo.config import EngineSettings, Settings


def engine_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/engine-settings", response_model=EngineSettings)
    def engine_settings() -> EngineSettings:
        return settings.public_view()

    return router
