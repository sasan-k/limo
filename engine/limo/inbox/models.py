from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Hold(BaseModel):
    id: str
    project: str
    ticket: str
    kind: Literal["budget"]
    reason: str
    created_at: str


class InboxItem(BaseModel):
    """Something waiting for a human: a budget hold, a resolver escalation, or an open spec question."""

    id: str
    project: str
    ticket: str | None = None
    requirement: str | None = None
    question: str | None = None
    kind: Literal["budget", "escalation", "question", "approval"]
    reason: str
    detail: str | None = None
    created_at: str
    link: str | None = None
    stage: Literal["plan", "build", "verify", "close"] | None = None
    run_id: str | None = None


class ContinueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response: str | None = Field(default=None, min_length=1, max_length=2000)
