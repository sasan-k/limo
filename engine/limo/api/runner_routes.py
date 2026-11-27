from fastapi import APIRouter

from limo.runner.models import PollResult, StepResult
from limo.runner.service import RunnerService


def runner_router(service: RunnerService) -> APIRouter:
    router = APIRouter()

    @router.post("/api/projects/{name}/step", response_model=StepResult)
    def step(name: str) -> StepResult:
        return service.step(name)

    @router.post("/api/projects/{name}/poll", response_model=PollResult)
    def poll(name: str) -> PollResult:
        return service.poll(name)

    return router
