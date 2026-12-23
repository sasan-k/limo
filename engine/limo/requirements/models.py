from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from limo.agents.models import Run, ToolCall
from limo.artifacts.models import ArtifactReview
from limo.requirements.importing import IssueSource

RequirementStatus = Literal["new", "specifying", "questions", "ticketed", "done", "failed"]


IMAGE_NAME = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.(png|jpg|jpeg|gif|webp)$"


class RequirementImage(BaseModel):
    """A picture pasted into the request: saved as `images/<name>`, which the body links to."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=IMAGE_NAME)
    data: str = Field(min_length=1, max_length=14_000_000)  # base64 (no data: prefix), at most 10 MB


class RequirementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=200_000)
    images: list[RequirementImage] = Field(default=[], max_length=30)  # new pictures; kept ones need none


class ImportIssueIn(BaseModel):
    """Import issue: the issue's number (`123`, `#123`) or URL on the project's repo."""

    model_config = ConfigDict(extra="forbid")

    issue: str = Field(min_length=1, max_length=500)


class Requirement(BaseModel):
    id: str
    title: str
    status: RequirementStatus
    error: str | None
    created_at: str
    review: ArtifactReview | None = None  # the branch its files wait on for review (limo/RQ-n)
    source: IssueSource | None = None  # the host issue it was imported from
    archived_at: str | None = None  # archived: off the board, the runner and the inbox until restored


class RequirementFile(BaseModel):
    path: str
    content: str


class SpecRun(BaseModel):
    """One spec run and what it loaded: `preload` calls were put into the prompt, the rest were tool calls."""

    run: Run
    calls: list[ToolCall]


class SourceChange(BaseModel):
    """The imported issue changed since it was brought in: what it says now, and what bringing it in does."""

    text: str  # the request as the issue now reads
    action: Literal["update", "revise", "none"]  # rewrite request.md · Revise tickets with it · work started


class RequirementTicket(BaseModel):
    id: str
    title: str
    status: str


class RequirementDetail(Requirement):
    body: str
    files: list[RequirementFile]
    runs: list[SpecRun]
    guide: Run | None = None  # the latest guide run (writes check.md once every ticket is done)
    revisable: bool = False  # ticketed and none of its tickets queued or past todo: Revise tickets works
    cancel_blocker: str = ""  # why Cancel is refused ('' : it can be cancelled with all its tickets)
    source_change: SourceChange | None = None  # its issue changed since import (checked on open)
    archive_blocker: str = ""  # why Archive is refused now ('' : it can be archived)
    tickets: list[RequirementTicket] = []  # its tickets, archived ones too
    images: list[str] = []  # the pictures in images/ (served at images/<name>)


class ArchiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    close_on_host: bool = False  # comment on and close its tickets' open issues and MRs


class ArchiveResult(BaseModel):
    """What Archive closed (or Restore reopened) on the repo host, and what failed there."""

    issues: list[int] = []
    mrs: list[int] = []
    errors: list[str] = []


class TicketFeedback(BaseModel):
    """What to change in a requirement's tickets: spec runs again with it and may rewrite them."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=20_000)


class GuideTick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checked: bool
