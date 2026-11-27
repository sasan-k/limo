from fastapi import APIRouter

from limo.incidents.models import Incident
from limo.runner.service import RunnerService


def incidents_router(runner: RunnerService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/incidents", response_model=list[Incident])
    def list_incidents(name: str) -> list[Incident]:
        return runner.incidents(name)

    return router
