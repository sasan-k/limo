from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from limo.agents.models import Run, RunActivityView, RunIn, ToolCall
from limo.agents.reports import RunReports
from limo.agents.service import RunService


def runs_router(service: RunService, reports: RunReports) -> APIRouter:
    router = APIRouter()

    @router.post("/api/projects/{name}/runs", status_code=202, response_model=Run)
    def start_run(name: str, body: RunIn) -> Run:
        return service.start(name, body)

    @router.get("/api/runs/{run_id}", response_model=Run)
    def get_run(run_id: str) -> Run:
        return service.get(run_id)

    @router.get("/api/runs/{run_id}/tool-calls", response_model=list[ToolCall])
    def list_tool_calls(run_id: str) -> list[ToolCall]:
        return service.tool_calls(run_id)

    @router.get("/api/runs/{run_id}/activity", response_model=RunActivityView)
    def get_activity(run_id: str) -> RunActivityView:
        return service.activity(run_id)

    @router.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
    def get_report(run_id: str) -> str:
        return reports.read(run_id)

    return router
