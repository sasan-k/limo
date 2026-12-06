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
    ]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=8000)


class PollResult(BaseModel):
    merged: list[str]
    changes_requested: list[str]


class RunnerSwitch(BaseModel):
    enabled: bool


class RunnerSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
