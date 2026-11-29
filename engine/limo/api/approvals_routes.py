from typing import Annotated

from fastapi import APIRouter, Path

from limo.api.budget_routes import FEATURE, TICKET
from limo.approvals.models import Approval, RejectIn
from limo.approvals.service import ApprovalService
from limo.runner.models import StepResult
from limo.runner.service import RunnerService

BASE = "/api/projects/{name}/features/{feature}/tickets/{ticket}"
FeaturePath = Annotated[str, Path(pattern=FEATURE)]
TicketPath = Annotated[str, Path(pattern=TICKET)]


def approvals_router(service: ApprovalService, runner: RunnerService) -> APIRouter:
    router = APIRouter()

    @router.get(f"{BASE}/approval", response_model=Approval)
    def get_approval(name: str, feature: FeaturePath, ticket: TicketPath) -> Approval:
        return service.pending(name, feature, ticket)

    @router.post(f"{BASE}/approve", response_model=StepResult)
    def approve(name: str, feature: FeaturePath, ticket: TicketPath) -> StepResult:
        return runner.approve(name, feature, ticket)

    @router.post(f"{BASE}/reject", response_model=StepResult)
    def reject(name: str, feature: FeaturePath, ticket: TicketPath, body: RejectIn) -> StepResult:
        return runner.reject(name, feature, ticket, body.note)

    return router
