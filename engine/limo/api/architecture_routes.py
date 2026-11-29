from typing import Annotated

from fastapi import APIRouter, Query

from limo.agents.models import Run
from limo.architecture.models import (
    ArchitectureOverview,
    ArchitectureRunIn,
    ContextDiff,
    ContextDoc,
    ContextVersion,
)
from limo.architecture.service import ArchitectureService

CONTEXT_PATH = r"^context(/[A-Za-z0-9_-][A-Za-z0-9._-]*)+\.md$"  # no segment starts with "."
VERSION = r"^[0-9a-f]{7,40}$"
ContextPath = Annotated[str, Query(pattern=CONTEXT_PATH)]


def architecture_router(service: ArchitectureService) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{name}/architecture")

    @router.get("", response_model=ArchitectureOverview)
    def get_architecture(name: str) -> ArchitectureOverview:
        return service.overview(name)

    @router.post("/runs", status_code=202, response_model=Run)
    def start_architecture(name: str, body: ArchitectureRunIn) -> Run:
        return service.start(name, body)

    @router.post("/push", response_model=ArchitectureOverview)
    def push_context(name: str) -> ArchitectureOverview:
        return service.push(name)

    @router.get("/file", response_model=ContextDoc)
    def get_context_file(name: str, path: ContextPath) -> ContextDoc:
        return service.file(name, path)

    @router.get("/history", response_model=list[ContextVersion])
    def get_context_history(name: str, path: ContextPath) -> list[ContextVersion]:
        return service.history(name, path)

    @router.get("/diff", response_model=ContextDiff)
    def get_context_diff(
        name: str, path: ContextPath, version: Annotated[str, Query(pattern=VERSION)]
    ) -> ContextDiff:
        return service.diff(name, path, version)

    return router
