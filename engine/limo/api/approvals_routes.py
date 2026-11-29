from typing import Annotated

from fastapi import APIRouter, Path

from limo.api.budget_routes import FEATURE, TICKET
from limo.approvals.models import Approval
from limo.approvals.service import ApprovalService


def approvals_router(service: ApprovalService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/features/{feature}/tickets/{ticket}/approval", response_model=Approval)
    def get_approval(
        name: str,
        feature: Annotated[str, Path(pattern=FEATURE)],
        ticket: Annotated[str, Path(pattern=TICKET)],
    ) -> Approval:
        return service.pending(name, feature, ticket)

    return router
