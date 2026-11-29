from pydantic import BaseModel

from limo.agents.models import Run


class TicketMr(BaseModel):
    """The ticket's newest merge request / pull request on the repo host."""

    number: int
    url: str
    state: str  # open | merged | closed
    kind: str  # "PR" on GitHub, "MR" on GitLab


class BoardTicket(BaseModel):
    id: str
    title: str
    requirement: str
    status: str
    scope: list[str]
    scenarios: list[str]
    depends_on: list[str]
    build_tries: int
    plan_tries: int
    mr: TicketMr | None = None


class Board(BaseModel):
    """One board per project: every ticket of every requirement document."""

    project: str
    statuses: list[str]
    tickets: list[BoardTicket]
    queued: list[str] = []  # todo tickets queued for the runner to plan, in board order


class ScenarioText(BaseModel):
    id: str
    text: str


class TicketDetail(BaseModel):
    """One ticket: map entry and state, its scenarios' Gherkin, its plan and its runs (newest first)."""

    ticket: BoardTicket
    scenarios: list[ScenarioText]
    plan: str | None
    runs: list[Run]
