from typing import Annotated

from fastapi import APIRouter, Query

from limo.board.models import REQUIREMENT_MAX_LENGTH, REQUIREMENT_PATTERN, TEXT_MAX_LENGTH, Board
from limo.board.service import BoardService

RequirementFilter = Annotated[
    str | None, Query(pattern=REQUIREMENT_PATTERN, max_length=REQUIREMENT_MAX_LENGTH)
]
TextFilter = Annotated[str | None, Query(max_length=TEXT_MAX_LENGTH)]


def board_router(service: BoardService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/board", response_model=Board)
    def get_board(name: str, requirement: RequirementFilter = None, text: TextFilter = None) -> Board:
        return service.board(name, requirement, text)

    return router
