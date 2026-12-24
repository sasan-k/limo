from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from limo.agents.models import Run


class StepResult(BaseModel):
    run: Run | None
    reason: Literal[
        "started",
        "run_active",
        "no_ready_ticket",
        "requirement_unmerged",
        "ticket_limit",
        "shipped",
        "resolving",
        "resolved",
        "needs_human",
        "answered",
        "done",
        "queued",
    ]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=8000)


class PollResult(BaseModel):
    merged: list[str]
    changes_requested: list[str]
    commented: list[str] = []  # of those, the ones with new MR comments (a human spoke: escalations close)
    waiting: list[str] = []  # not read now: a run of the ticket is under way
    capped: list[str] = []  # new comments after as many review rounds as allowed: a person decides
    unparked: list[str] = []  # back in review: its MR went green with nothing left for the fix pass
    retried: list[str] = []  # the fix pass found nothing to change: the failed pipeline runs again
    triage: list[
        str
    ] = []  # new reviewer comments or a red pipeline (no conflict): the resolver triages first


class RunnerSwitch(BaseModel):
    enabled: bool


class RunnerSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
