from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from limo.artifacts.models import ArtifactReview, ReviewNote
from limo.requirements.models import SpecRun

ArchitectureMode = Literal["init-existing", "init-new", "refresh", "revise"]
ContextGroup = Literal["snapshot", "rules", "decisions", "questions"]


class ArchitectureRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ArchitectureMode
    stack: str | None = Field(default=None, max_length=500)
    feedback: str | None = Field(
        default=None, max_length=5000
    )  # revise: typed on the page, beside MR comments


class ContextFile(BaseModel):
    path: str
    group: ContextGroup
    status: str | None = None  # an ADR's `status:` line


class ContextDoc(BaseModel):
    path: str
    content: str


class ContextVersion(BaseModel):
    version: str
    saved_at: str
    message: str


class ContextDiff(BaseModel):
    version: str
    diff: str


class ArchitectureOverview(BaseModel):
    """`context/` files on the open architecture branch (else the default branch), the latest architecture
    runs, whether one can start, and the branch's review."""

    branch: str  # where the files shown come from
    base: str  # the repo's default branch
    files: list[ContextFile]
    runs: list[SpecRun]
    blocked: str | None
    unpushed: int
    review: ArtifactReview | None
    feedback: list[ReviewNote] = []  # MR comments no revise run has applied yet
    todos: list[ReviewNote] = []  # what feedback runs left for the human (open until marked done)
