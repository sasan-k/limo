from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from limo.projects.models import Project

Stage = Literal["plan", "build", "verify", "close", "qa"]  # qa: its proof, before the first MR
Decision = Literal["approved", "rejected", "rerun", "escalated"]

STAGE_RESULT: dict[str, str] = {"plan": "planned", "build": "built", "verify": "verified", "close": "review"}
STAGE_INPUT: dict[str, str] = {"plan": "todo", "build": "planned", "verify": "built", "close": "verified"}


class Approval(BaseModel):
    run_id: str
    ticket: str
    stage: Stage
    result_status: str
    created_at: str
    attempt: int = 1


class PendingApproval(Approval):
    """A pending approval with its project's name (Inbox)."""

    project: str


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@dataclass(frozen=True)
class Rejected:
    run_id: str
    ticket: str
    stage: Stage
    note: str


@dataclass(frozen=True)
class Rejection:
    project: Project
    approval: Approval
    escalate: bool
