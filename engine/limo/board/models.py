from pydantic import BaseModel

from limo.agents.models import Run


class TicketMr(BaseModel):
    """The ticket's newest merge request / pull request on the repo host."""

    number: int
    url: str
    state: str  # open | merged | closed
    kind: str  # "PR" on GitHub, "MR" on GitLab


REQUIREMENT_PATTERN = r"^[A-Za-z0-9._-]+$"
REQUIREMENT_MAX_LENGTH = 100
TEXT_MAX_LENGTH = 200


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
    part_of: str = ""  # the ticket this one is a part of (Plan split it across repos); "" for none
    repo: str | None = None  # the repo its plan names; None before a plan or without that line


class Board(BaseModel):
    """One board per project: every ticket of every requirement document."""

    project: str
    statuses: list[str]
    requirements: list[str]  # every requirement document (RQ-n) of the project, unfiltered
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
