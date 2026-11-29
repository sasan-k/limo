from pydantic import BaseModel, ConfigDict, Field

from limo.agents.models import Run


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


class Board(BaseModel):
    """One board per project: every ticket of every requirement document."""

    project: str
    statuses: list[str]
    tickets: list[BoardTicket]
    next: str | None = None  # the todo ticket a human picked to plan next


class NextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str = Field(pattern=r"^TKT-\d+$")


class ScenarioText(BaseModel):
    id: str
    text: str


class TicketDetail(BaseModel):
    """One ticket: map entry and state, its scenarios' Gherkin, its plan and its runs (newest first)."""

    ticket: BoardTicket
    scenarios: list[ScenarioText]
    plan: str | None
    runs: list[Run]
