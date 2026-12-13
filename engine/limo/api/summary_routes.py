from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import PlainTextResponse

from limo.summary.models import TicketSummary
from limo.summary.service import TicketSummarizer
from limo.summary.troubleshoot import TroubleshootReport

TKT = r"^TKT-\d+$"


def summary_router(service: TicketSummarizer, troubleshoot: TroubleshootReport) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/board/{ticket}/summary", response_model=TicketSummary | None)
    def latest(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> TicketSummary | None:
        return service.latest(name, ticket)

    @router.post("/api/projects/{name}/board/{ticket}/summary", response_model=TicketSummary)
    def summarize(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> TicketSummary:
        """Ask Haiku for a few bullets on the ticket's history (waits for the answer, ~10–30 s)."""
        return service.summarize(name, ticket)

    @router.get("/api/projects/{name}/board/{ticket}/troubleshoot", response_class=PlainTextResponse)
    def troubleshooting(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> str:
        """Everything recorded about the ticket as one Markdown page, to paste into a support chat (read-only:
        no host or agent call)."""
        return troubleshoot.report(name, ticket)

    return router
