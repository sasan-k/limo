from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ApprovalMode = Literal["auto", "manual"]


NAME = r"^[a-z0-9][a-z0-9-]{0,39}$"
GIT_URL = r"^(https://|ssh://|git@|file://)\S+$"
Host = Literal["github", "gitlab"]


class RepoCheckIn(BaseModel):
    """A repo to test before it is added: is the URL reachable, may the token push?"""

    model_config = ConfigDict(extra="forbid")

    git_url: str = Field(min_length=1, max_length=500, pattern=GIT_URL)
    host: Host


class ProjectIn(RepoCheckIn):
    name: str = Field(pattern=NAME)


class RepoIn(ProjectIn):
    """Another repo of a project; its name is how plans and tickets refer to it."""


class Repo(BaseModel):
    name: str
    git_url: str
    host: Host
    default_branch: str
    workspace: str
    created_at: str
    primary: bool = False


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

    def repo(self) -> Repo:
        """The project's own clone, its first repo (it holds the shared work/ dir)."""
        return Repo(
            name=self.name,
            git_url=self.git_url,
            host=self.host,
            default_branch=self.default_branch,
            workspace=self.workspace,
            created_at=self.created_at,
            primary=True,
        )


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


LOGIN = r"^@?[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"


class Reviewers(BaseModel):
    """Host logins asked to review and approve this repo's MRs whenever Limo asks for a review."""

    reviewers: list[str]


class ReviewersBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewers: list[Annotated[str, Field(pattern=LOGIN)]] = Field(max_length=10)


LABEL = r"^[^,\n]{1,100}$"  # a GitLab/GitHub label: no comma (hosts take a comma-separated list), one line


class Labels(BaseModel):
    """Labels put on every MR/PR Limo opens in this repo."""

    labels: list[str]


class LabelsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    labels: list[Annotated[str, Field(pattern=LABEL)]] = Field(max_length=20)


class AutoMerge(BaseModel):
    """Whether Limo opens this repo's MRs/PRs with auto-merge on (merged by the host once its pipeline and
    approvals pass)."""

    auto_merge: bool


class AutoMergeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_merge: bool


class CommitAuthorBody(BaseModel):
    """The author of the repo's commits; both empty drops it and the user's git config applies."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=100, pattern=r"^[^<>\n]*$")
    email: str = Field(max_length=200, pattern=r"^([^\s@<>]+@[^\s@<>]+)?$")

    @model_validator(mode="after")
    def _both_or_neither(self) -> "CommitAuthorBody":
        if bool(self.name.strip()) != bool(self.email):
            raise ValueError("give both a name and an email, or neither")
        return self


class CommitAuthor(BaseModel):
    name: str
    email: str
    scope: Literal["repo", "user", "none"]
