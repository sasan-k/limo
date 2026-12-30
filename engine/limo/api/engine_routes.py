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


class DocsSwitch(BaseModel):
    """On: after QA, the Docs agent updates the project's user guide when the change affects it. Default
    `LIMO_DOCS_STAGE` (on); read live, no restart."""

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

        def switch(path: str, name: str, default: bool, view: type[TriageSwitch] | type[DocsSwitch]) -> None:
            @router.get(path, response_model=view, name=f"get_{name}")
            def get_switch() -> dict[str, bool]:
                return {"enabled": repo.get(name, default)}

            @router.put(path, response_model=view, name=f"set_{name}")
            def set_switch(body: TriageSwitch) -> dict[str, bool]:
                repo.set(name, body.enabled)
                return get_switch()

        switch("/api/triage", "triage", settings.triage_feedback, TriageSwitch)
        switch("/api/docs-agent", "docs", settings.docs_stage, DocsSwitch)

    return router
