from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ApprovalMode = Literal["auto", "manual"]


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    git_url: str = Field(min_length=1, max_length=500, pattern=r"^(https://|ssh://|git@|file://)\S+$")
    host: Literal["github", "gitlab"]


class ApprovalModeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_mode: ApprovalMode


class Project(BaseModel):
    id: str
    name: str
    git_url: str
    host: Literal["github", "gitlab"]
    status: Literal["ready"]
    default_branch: str
    workspace: str
    created_at: str
    approval_mode: ApprovalMode = "auto"


class DefaultBranchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,99}$")

    @field_validator("branch")
    @classmethod
    def _no_dot_dot(cls, branch: str) -> str:
        if ".." in branch:
            raise ValueError("a branch name cannot contain '..'")
        return branch


class ConnectionCheck(BaseModel):
    name: Literal["git", "host", "push"]
    ok: bool
    detail: str


class ConnectionReport(BaseModel):
    ok: bool
    checks: list[ConnectionCheck]


class SyncResult(BaseModel):
    default_branch: str
    pulled: int
