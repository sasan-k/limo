from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from limo.cost.models import TokenCounts

RunStatus = Literal["queued", "running", "succeeded", "failed", "interrupted"]
StoryKind = Literal["says", "step", "passed", "problem", "deviation", "stopped", "failed"]
StepState = Literal["pending", "running", "passed", "problem", "stopped", "earlier"]


class Agent(BaseModel):
    name: str
    prompt: str
    references: list[str]
    model: str | None = None


class ModelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,63}$")  # gateway ids: a/b:1, x@date


# A run's note goes into its task: a replan or reject note, a chosen stack, or review feedback to apply.
NOTE_LIMIT = 20_000


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: Literal[
        "architecture",
        "spec",
        "plan",
        "build",
        "verify",
        "close",
        "resolver",
        "guide",
        "auditor",
        "troubleshooter",
        "triage",
        "qa",
        "docs",
    ]
    requirement: str | None = Field(default=None, pattern=r"^RQ-\d+$")
    ticket: str | None = Field(default=None, pattern=r"^TKT-\d+$")
    args: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9 =-]{0,79}$")
    ticket_status: str | None = Field(default=None, pattern=r"^[a-z]+$")
    note: str | None = Field(default=None, max_length=NOTE_LIMIT)


class RunGit(BaseModel):
    """A build run's worktree when it ended: what it left uncommitted, the commits it made and the branch's
    local commits not on origin (None: origin has no such branch yet)."""

    uncommitted: int
    files: list[str]
    commits: int
    unpushed: int | None


class Run(BaseModel):
    id: str
    project: str
    agent: str
    requirement: str | None
    ticket: str | None
    status: RunStatus
    model: str
    output: str | None
    error: str | None
    created_at: str
    finished_at: str | None
    tokens: TokenCounts | None = None
    cost: str | None = None
    args: str | None = None
    ticket_status: str | None = None
    end_status: str | None = None  # the ticket's status when the run finished (None: unfinished or older run)
    note: str | None = None
    attempt: int = 1
    tool_calls: int | None = None  # tools the agent called in this run
    git: RunGit | None = None  # build runs: the worktree's git state when the run ended


class ToolCall(BaseModel):
    seq: int
    name: str
    target: str
    status: Literal["ok", "error", "rejected"]
    summary: str


class FinishedCall(ToolCall):
    at: str  # when it finished (when it was recorded)


class ActivityEvent(BaseModel):
    at: str
    kind: str  # says, thinks, calls, result, error, turn, system, done
    text: str


class StoryItem(BaseModel):
    """One line of a run's story in plain words (limo.agents.story)."""

    at: str
    kind: StoryKind
    step: str | None = None  # STEP-n, "final check" or "doc updates" the line is about
    text: str
    detail: str | None = None  # a failed command's error


class PlanStep(BaseModel):
    """A step of the build's plan and how far the run got with it."""

    id: str
    title: str
    state: StepState


class InFlightCall(BaseModel):
    name: str
    target: str
    started_at: str


class RunProcess(BaseModel):
    pid: int
    elapsed_s: int
    command: str


class RunActivityView(BaseModel):
    """What a run is doing now (GET /api/runs/{id}/activity): its live session (None: no agent session
    open: queued, between build windows, or finished), the tool calls in flight,
    its processes, the latest finished tool calls, and the limits that end a quiet run."""

    run_id: str
    status: RunStatus
    created_at: str
    now: str
    session_started_at: str | None
    last_event_at: str | None
    events: list[ActivityEvent]
    in_flight: list[InFlightCall]
    processes: list[RunProcess]
    last_calls: list[FinishedCall]
    command_timeout_s: float
    run_timeout_s: float
    story: list[StoryItem] = []  # the run in plain words, oldest first (kept for the whole run)
    steps: list[PlanStep] = []  # a build's plan steps and their state


def call_summary(text: str, status: str) -> str:
    """What a tool call's record keeps of its result: the start of a success; more of a failure, whose error
    is what a human reads to see why a run got stuck (Inbox › Failed commands)."""
    return text[:200] if status == "ok" else text[:1200]
