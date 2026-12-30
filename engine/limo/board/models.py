from typing import Literal

from pydantic import BaseModel

from limo.agents.build_model import BuildModel
from limo.agents.models import Run
from limo.cost.models import TicketSpend


class TicketMr(BaseModel):
    """The ticket's newest merge request / pull request on the repo host."""

    number: int
    url: str
    state: str  # open | merged | closed
    kind: str  # "PR" on GitHub, "MR" on GitLab
    approved: bool = False  # approved on the host at the last check
    auto_merge: str = ""  # '' not checked | on | off (repo setting) | waiting (depends_on) | refused
    auto_merge_error: str = ""  # the host's reason when refused


class MrLogEntry(BaseModel):
    """What one MR check did about merging (auto-merge on, refused and why, waiting, skipped); `tries` checks
    in a row said the same, the last at `last_at`."""

    number: int
    at: str
    last_at: str
    tries: int
    text: str
    kind: Literal["event", "check"] = "event"  # check: what one MR check decided (one per check, folded)


class TicketIssue(BaseModel):
    """The ticket's issue on the repo host (one per ticket, labelled `limo:<status>`)."""

    number: int
    url: str


class TicketMove(BaseModel):
    """One status change of a ticket: who moved it (limo, an agent run, or fx by hand) and why."""

    at: str
    from_status: str
    to_status: str
    by: str
    run_id: str | None = None
    reason: str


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
    issue: TicketIssue | None = None
    moved: TicketMove | None = None  # its latest status change (why it is in this column)
    part_of: str = ""  # the ticket this one is a part of (Plan split it across repos); "" for none
    repo: str | None = None  # the repo its plan names; None before a plan or without that line


class BatchPlan(BaseModel):
    """The project's batch plan run while it waits for a free agent slot (queued) or runs."""

    run_id: str
    status: Literal["queued", "running"]
    tickets: list[str]


class Board(BaseModel):
    """One board per project: every ticket of every requirement document."""

    project: str
    statuses: list[str]
    requirements: list[str]  # every requirement document (RQ-n) of the project, unfiltered
    tickets: list[BoardTicket]
    queued: list[str] = []  # todo tickets queued for the runner to plan, in board order
    revisions: list[
        str
    ] = []  # of those queued, the ones that have a plan: the runner plans them again itself
    batch: BatchPlan | None = None


class ScenarioText(BaseModel):
    id: str
    text: str


class TicketDetail(BaseModel):
    """One ticket: map entry and state, its scenarios' Gherkin, its plan and its runs (newest first)."""

    ticket: BoardTicket
    brief: str | None = None  # spec's plain words: what changes and what one sees after, with examples
    spec: str = ""  # markdown: requirement document, scope, dependencies, REQs, NFRs, answered questions
    scenarios: list[ScenarioText]
    plan: str | None
    runs: list[Run]
    shared_runs: list[
        Run
    ] = []  # runs it shares with other tickets (a batch plan), newest first; its share: other_spend
    other_spend: list[
        TicketSpend
    ] = []  # its cost outside its own runs, per agent (audit, batch share, summary)
    moves: list[TicketMove] = []  # its status history, newest first
    ticketed_at: str | None = None  # when the spec run that wrote it finished
    merge_log: list[MrLogEntry] = []  # what each MR check did about merging, newest first
    resolver_watch: str = ""  # the open MR's latest check: why the resolver was or was not handed it
    resolver_watch_at: str | None = None  # when that check ran
    started: bool = False  # a human started its build (Start build): it runs outside the active limit
    replan: bool = False  # todo with a plan already: sent back to Plan, to be planned again
    waiting_on: list[str] = []  # tickets it depends on that are not done yet
    build_model: BuildModel | None = None  # the model its build runs with, and who picked it
    review_rounds: int = 0  # MR review rounds so far (reviewer comment files TKT-n-review-<k>.md)
    review_round_limit: int = 0  # rounds before a person decides; 0: no limit


class TicketDocs(BaseModel):
    """A ticket's long texts, loaded when its details open them: spec, scenarios' Gherkin and plan."""

    spec: str = ""
    scenarios: list[ScenarioText]
    plan: str | None
