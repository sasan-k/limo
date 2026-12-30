from typing import Annotated

from fastapi import APIRouter, Path, Query
from fastapi.responses import FileResponse

from limo.api.budget_routes import TICKET
from limo.checks.evidence import FILE_NAME, MEDIA
from limo.checks.models import TicketProof
from limo.checks.service import CheckService

BASE = "/api/projects/{name}/tickets/{ticket}/proof"
TicketPath = Annotated[str, Path(pattern=TICKET)]


def checks_router(service: CheckService) -> APIRouter:
    router = APIRouter()

    @router.get(BASE, response_model=TicketProof)
    def get_proof(
        name: str, ticket: TicketPath, round: Annotated[int | None, Query(ge=1)] = None
    ) -> TicketProof:
        """What QA saw using the change (its newest round, or `round`), and what Docs changed."""
        return service.proof(name, ticket, round)

    @router.get(BASE + "/{round}/{file}", response_class=FileResponse)
    def get_evidence(
        name: str,
        ticket: TicketPath,
        round: Annotated[int, Path(ge=1)],
        file: Annotated[str, Path(pattern=FILE_NAME)],
    ) -> FileResponse:
        """One evidence file: a kept call or command (JSON), a screenshot, a video."""
        path = service.evidence(name, ticket, round, file)
        return FileResponse(
            path, media_type=MEDIA[path.suffix], headers={"X-Content-Type-Options": "nosniff"}
        )

    return router
