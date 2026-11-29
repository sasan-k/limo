from typing import Annotated

from fastapi import APIRouter, Path

from limo.board.models import Board, NextIn, TicketDetail
from limo.board.service import BoardService

TKT = r"^TKT-\d+$"


def board_router(service: BoardService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/board", response_model=Board)
    def get_board(name: str) -> Board:
        return service.board(name)

    @router.put("/api/projects/{name}/board/next", response_model=Board)
    def pick_next(name: str, body: NextIn) -> Board:
        return service.pick_next(name, body.ticket)

    @router.delete("/api/projects/{name}/board/next", response_model=Board)
    def unpick_next(name: str) -> Board:
        return service.unpick_next(name)

    @router.get("/api/projects/{name}/board/{ticket}", response_model=TicketDetail)
    def get_ticket(name: str, ticket: Annotated[str, Path(pattern=TKT)]) -> TicketDetail:
        return service.ticket(name, ticket)

    return router
