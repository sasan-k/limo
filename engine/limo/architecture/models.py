from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from limo.requirements.models import SpecRun

ArchitectureMode = Literal["init-existing", "init-new", "refresh"]
ContextGroup = Literal["snapshot", "rules", "decisions", "questions"]


class ArchitectureRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ArchitectureMode
    stack: str | None = Field(default=None, max_length=500)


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
    """`context/` files on the default branch, the latest architecture runs, and whether one can start."""

    branch: str
    files: list[ContextFile]
    runs: list[SpecRun]
    blocked: str | None
    unpushed: int
