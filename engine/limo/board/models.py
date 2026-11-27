from pydantic import BaseModel


class BoardTicket(BaseModel):
    id: str
    title: str
    requirement: str
    status: str
    depends_on: list[str]
    build_tries: int
    plan_tries: int


class Board(BaseModel):
    """One board per project: every ticket of every requirement document."""

    project: str
    statuses: list[str]
    tickets: list[BoardTicket]
