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
    """Something waiting for a human: a budget hold, a resolver escalation, an open spec question, a ticket
    awaiting approval, or a review to-do (what an architecture feedback run could not do itself)."""

    id: str
    project: str
    ticket: str | None = None
    requirement: str | None = None
    question: str | None = None
    kind: Literal["budget", "escalation", "question", "approval", "todo"]
    reason: str
    detail: str | None = None
    created_at: str
    link: str | None = None
    stage: Literal["plan", "build", "verify", "close"] | None = None
    choices: list[Literal["plan", "build", "verify", "close"]] = []  # stages an escalation can go to
    run_id: str | None = None  # an approval's held run; an escalation's run that went wrong
    repo: str | None = None  # a to-do's repo
    subject: str | None = None  # a to-do's review: 'architecture' or 'RQ-n'


class RetryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["plan", "build", "verify", "close"] | None = None


class ContinueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response: str | None = Field(default=None, min_length=1, max_length=2000)
