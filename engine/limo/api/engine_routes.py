from pathlib import Path

from fastapi import APIRouter

from limo.config import REPO_ROOT, EngineSettings, Settings
from limo.version import EngineVersion, VersionInfo


def engine_router(settings: Settings, root: Path = REPO_ROOT) -> APIRouter:
    router = APIRouter()
    version = VersionInfo(root)

    @router.get("/api/version", response_model=EngineVersion)
    def engine_version() -> EngineVersion:
        """The commit the engine runs; `stale` once the checkout moved on (pull without restart)."""
        return version.get()

    @router.get("/api/engine-settings", response_model=EngineSettings)
    def engine_settings() -> EngineSettings:
        return settings.public_view()

    return router
