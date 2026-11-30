from typing import Literal

from pydantic import BaseModel

from limo.agents.models import RunStatus

AgentState = Literal["idle", "active", "stuck"]
Outcome = Literal["moved", "blocked", "no_change", "failed", "running", "done", "escalated"]


class LastRun(BaseModel):
    id: str
    status: RunStatus
    tokens: int
    started_at: str
    finished_at: str | None
    duration_s: int | None
    tries: int


class AgentCard(BaseModel):
    agent: str
    model: str
    state: AgentState
    project: str | None
    requirement: str | None
    ticket: str | None
    cost: str
    last_run: LastRun | None


class RecentRun(BaseModel):
    """One agent run for the Agents page list: who, on what, what came of it, what it cost."""

    id: str
    project: str
    agent: str
    requirement: str | None
    ticket: str | None
    status: RunStatus
    attempt: int
    started_at: str
    finished_at: str | None
    result: str  # e.g. "planned → built", "stayed planned", "retry build", "failed: timeout"
    outcome: Outcome
    cost: str
