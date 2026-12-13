from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import PlainTextResponse

from limo.agents.models import Run
from limo.summary.diagnose import Diagnosis, TroubleshootAgent
from limo.summary.models import TicketSummary
from limo.summary.service import TicketSummarizer
from limo.summary.troubleshoot import TroubleshootReport

TKT = r"^TKT-\d+$"


def summary_router(
    service: TicketSummarizer, troubleshoot: TroubleshootReport, diagnose: TroubleshootAgent
) -> APIRouter:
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

    @router.post(
        "/api/projects/{name}/board/{ticket}/troubleshoot/diagnose", response_model=Run, status_code=201
    )
    def start_diagnose(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> Run:
        """Start the troubleshooter: it finds why the ticket loops or is stuck and how to fix it (in the
        project or in Limo), and writes its diagnosis. 409 while one runs."""
        return diagnose.start(name, ticket)

    @router.get("/api/projects/{name}/board/{ticket}/troubleshoot/diagnosis", response_model=Diagnosis)
    def diagnosis(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> Diagnosis:
        """The latest Diagnose run of the ticket and its diagnosis (null until written)."""
        return diagnose.diagnosis(name, ticket)

    return router
