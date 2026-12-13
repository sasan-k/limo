from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from limo.config import REPO_ROOT, EngineSettings, Settings
from limo.store.switches import SwitchRepo
from limo.version import EngineVersion, VersionInfo


class TriageSwitch(BaseModel):
    """On: new MR feedback, a fix pass's questions and a stalled MR go to triage and the resolver before any
    person. Default `LIMO_TRIAGE_FEEDBACK` (on); read live, no restart."""

    enabled: bool


def engine_router(
    settings: Settings, root: Path = REPO_ROOT, switches: SwitchRepo | None = None
) -> APIRouter:
    router = APIRouter()
    version = VersionInfo(root)

    @router.get("/api/version", response_model=EngineVersion)
    def engine_version() -> EngineVersion:
        """The commit the engine runs; `stale` once the checkout moved on (pull without restart)."""
        return version.get()

    @router.get("/api/engine-settings", response_model=EngineSettings)
    def engine_settings() -> EngineSettings:
        return settings.public_view()

    if switches is not None:
        repo = switches

        @router.get("/api/triage", response_model=TriageSwitch)
        def get_triage() -> TriageSwitch:
            return TriageSwitch(enabled=repo.get("triage", settings.triage_feedback))

        @router.put("/api/triage", response_model=TriageSwitch)
        def set_triage(body: TriageSwitch) -> TriageSwitch:
            repo.set("triage", body.enabled)
            return TriageSwitch(enabled=repo.get("triage", settings.triage_feedback))

    return router
