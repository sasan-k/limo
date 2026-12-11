from typing import Annotated

from fastapi import APIRouter, Path, Query

from limo.agents.build_model import BuildModel
from limo.agents.models import ModelIn
from limo.board.models import (
    REQUIREMENT_MAX_LENGTH,
    REQUIREMENT_PATTERN,
    TEXT_MAX_LENGTH,
    Board,
    TicketDetail,
    TicketDocs,
)
from limo.board.service import BoardService

TKT = r"^TKT-\d+$"
RequirementFilter = Annotated[
    str | None, Query(pattern=REQUIREMENT_PATTERN, max_length=REQUIREMENT_MAX_LENGTH)
]
TextFilter = Annotated[str | None, Query(max_length=TEXT_MAX_LENGTH)]


def board_router(service: BoardService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/board", response_model=Board)
    def get_board(name: str, requirement: RequirementFilter = None, text: TextFilter = None) -> Board:
        return service.board(name, requirement, text)

    @router.put("/api/projects/{name}/board/queue/{ticket}", response_model=Board)
    def enqueue(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> Board:
        return service.enqueue(name, ticket)

    @router.delete("/api/projects/{name}/board/queue/{ticket}", response_model=Board)
    def dequeue(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> Board:
        return service.dequeue(name, ticket)

    @router.get("/api/projects/{name}/board/{ticket}", response_model=TicketDetail)
    def get_ticket(name: str, ticket: Annotated[str, Path(pattern=TKT)], docs: bool = True) -> TicketDetail:
        return service.ticket(name, ticket, docs)

    @router.get("/api/projects/{name}/board/{ticket}/docs", response_model=TicketDocs)
    def get_ticket_docs(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> TicketDocs:
        return service.docs(name, ticket)

    @router.put("/api/projects/{name}/tickets/{ticket}/build-model", response_model=BuildModel)
    def set_build_model(name: str, ticket: Annotated[str, Path(pattern=TKT)], body: ModelIn) -> BuildModel:
        return service.set_build_model(name, ticket, body.model)

    @router.delete("/api/projects/{name}/tickets/{ticket}/build-model", response_model=BuildModel)
    def reset_build_model(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> BuildModel:
        return service.set_build_model(name, ticket, None)

    return router
