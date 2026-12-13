from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

IncidentStatus = Literal["open", "resolved", "needs_human"]


class Incident(BaseModel):
    id: str
    ticket: str
    k: int
    trigger: str
    status: IncidentStatus
    action: str | None
    run_id: str | None
    human_input: bool


@dataclass(frozen=True)
class IncidentRow:
    id: str
    ticket: str
    k: int
    trigger: str
    status: IncidentStatus
    run_id: str | None
    resolver_run_id: str | None
    action: str | None
    note_pending: bool = False
    ask: str | None = None
    reply: str | None = None
    human_input: bool = False
    last_comment_id: str | None = None
    detail: str | None = None


class AuditRun(BaseModel):
    """A run in a resolver audit entry: the stage run that went wrong, or the resolver run."""

    id: str
    agent: str
    status: str
    model: str
    error: str | None = None
    args: str | None = None
    cost: str | None = None


class AuditMove(BaseModel):
    at: str
    from_status: str
    to_status: str
    reason: str


AuditOutcome = Literal["running", "applied", "suggested", "escalated", "sent_to_you", "failed", "replied"]


class ResolverAudit(BaseModel):
    """One incident, end to end: why the ticket went to the resolver, who sent it, what the resolver found
    and chose, and what came of it (its action, a human's pick, the ticket moves it caused)."""

    id: str
    ticket: str
    k: int
    opened_at: str
    trigger: str
    why: str  # the trigger in plain words
    sent_by: Literal["runner", "human", "verify"]
    sent_by_text: str
    reply: str | None = None  # the human reply that sent it (Inbox Continue), or the reply it is waiting on
    ticket_status: str | None = None  # the ticket's status when the incident opened (from its bundle)
    stage_run: AuditRun | None = None
    resolver_run: AuditRun | None = None
    diagnosis: str | None = None
    confidence: str | None = None
    reasoning: str | None = None
    action: str | None = None  # the action JSON the resolver returned (or a human's pick)
    outcome: AuditOutcome
    outcome_text: str
    ask: str | None = None
    detail: str | None = None
    moves: list[AuditMove] = []
    bundle: str | None = None  # work/incidents/TKT-n-<k>.md
    report: str | None = None  # work/reports/TKT-n-resolve-<k>.md
    decided_by: Literal["rule", "triage", "resolver", "human"] | None = None  # who made the decision
    came_back: bool | None = None  # a triage: new feedback reached the ticket after it (None: not a triage)
