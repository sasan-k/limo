from typing import Annotated

from fastapi import APIRouter, Path

from limo.api.budget_routes import TICKET
from limo.approvals.models import Approval, RejectIn
from limo.approvals.service import ApprovalService
from limo.runner.models import StepResult
from limo.runner.service import RunnerService

BASE = "/api/projects/{name}/tickets/{ticket}"
TicketPath = Annotated[str, Path(pattern=TICKET)]


def approvals_router(service: ApprovalService, runner: RunnerService) -> APIRouter:
    router = APIRouter()

    @router.get(f"{BASE}/approval", response_model=Approval)
    def get_approval(name: str, ticket: TicketPath) -> Approval:
        return service.pending(name, ticket)

    @router.post(f"{BASE}/approve", response_model=StepResult)
    def approve(name: str, ticket: TicketPath) -> StepResult:
        return runner.approve(name, ticket)

    @router.post(f"{BASE}/reject", response_model=StepResult)
    def reject(name: str, ticket: TicketPath, body: RejectIn) -> StepResult:
        return runner.reject(name, ticket, body.note)

    @router.post(f"{BASE}/rerun-qa", response_model=StepResult)
    def rerun_qa(name: str, ticket: TicketPath) -> StepResult:
        return runner.rerun_qa(name, ticket)

    return router
