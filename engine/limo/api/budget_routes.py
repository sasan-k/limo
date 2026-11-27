from typing import Annotated

from fastapi import APIRouter, Path

from limo.budget.models import BudgetIn, Defaults, DefaultsIn, TicketBudget
from limo.budget.service import BudgetService

TICKET = r"^TKT-\d+$"


def budget_router(service: BudgetService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/budgets/defaults", response_model=Defaults)
    def get_defaults() -> Defaults:
        return service.get_defaults()

    @router.put("/api/budgets/defaults", response_model=Defaults)
    def set_defaults(body: DefaultsIn) -> Defaults:
        return service.set_defaults(body)

    @router.get("/api/projects/{name}/tickets/{ticket}/budget", response_model=TicketBudget)
    def get_budget(
        name: str,
        ticket: Annotated[str, Path(pattern=TICKET)],
    ) -> TicketBudget:
        return service.status(name, ticket)

    @router.put("/api/projects/{name}/tickets/{ticket}/budget", response_model=TicketBudget)
    def set_budget(
        name: str,
        ticket: Annotated[str, Path(pattern=TICKET)],
        body: BudgetIn,
    ) -> TicketBudget:
        return service.set_budget(name, ticket, body)

    return router
