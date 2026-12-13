import json
from dataclasses import dataclass
from typing import Literal, Protocol

# Starts every comment Limo writes on an MR/PR, so reading the discussion back skips Limo's own replies (with
# glab, Limo comments as the user, so the author cannot tell them apart).
LIMO_MARK = "<!-- agent -->"  # hidden marker on every comment the engine posts (never read back as feedback)
OWN_MARKS = (LIMO_MARK, "<!-- limo -->")  # the marker before 2026-12-06 too


class HostError(Exception):
    pass


@dataclass(frozen=True)
class HostProject:
    name: str
    git_url: str
    kind: str


@dataclass(frozen=True)
class MergeRequestRef:
    number: int
    url: str


@dataclass(frozen=True)
class IssueRef:
    number: int
    url: str


@dataclass(frozen=True)
class ReviewComment:
    id: str
    body: str
    author: str = ""  # the host login of who wrote it


@dataclass(frozen=True)
class MrChanges:
    """MR/PR settings a review asked for; None / empty leaves that setting as it is."""

    description: str | None = None
    title: str | None = None
    labels: tuple[str, ...] = ()  # added to the ones already there
    assignee: str | None = None  # a host login, or "me" (the signed-in user)
    state: Literal["open", "closed"] | None = None  # close it, or reopen it


@dataclass(frozen=True)
class IssueComment:
    id: str
    body: str
    mine: bool


@dataclass(frozen=True)
class HostIssue:
    """An issue as the host has it: what Import issue reads into a requirement."""

    number: int
    url: str
    title: str
    body: str
    state: Literal["open", "closed"]
    labels: tuple[str, ...] = ()
    comments: tuple[ReviewComment, ...] = ()  # human comments, oldest first; none the engine wrote


@dataclass(frozen=True)
class LinkedWork:
    """Work already started on an issue: a branch of the repo, and its open MR/PR when it has one."""

    branch: str
    pr: int = 0
    pr_url: str = ""


@dataclass(frozen=True)
class RepoPermissions:
    can_push: bool


CiState = Literal["none", "running", "success", "failed"]


@dataclass(frozen=True)
class MrStatus:
    state: Literal["open", "merged", "closed"]
    approved: bool
    change_requests: list[ReviewComment]
    head_sha: str = ""  # the branch's newest commit on the host
    ci: CiState = "none"  # the head commit's pipeline / checks; "none" when it has none
    ci_failed: tuple[str, ...] = ()  # the failed jobs / checks: "name — url"
    auto_merge: bool = False  # auto-merge is on (merged by the host once its pipeline and approvals pass)


class RepoHost(Protocol):
    def open_merge_request(
        self, project: HostProject, branch: str, base: str, title: str
    ) -> MergeRequestRef: ...

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        """The newest MR/PR (any state) whose source is `branch`, or None."""
        ...

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        """Turn auto-merge on: 'on', or 'merged' when the host would not (GitHub: the PR is already clean,
        i.e. ready to merge now) and merged it straight away."""
        ...

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus: ...

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        """Run the failed jobs of the MR/PR's head pipeline again (a job that timed out or flaked); False
        when there is no failed pipeline to retry."""
        ...

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        """Every human comment on the MR/PR, oldest first: its discussion and review bodies, by anyone
        (the user included), but none Limo wrote (`LIMO_MARK`)."""
        ...

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        """Post `body` (it starts with `LIMO_MARK`) on the MR/PR's discussion."""
        ...

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        """Set the MR/PR's description, add labels, set the assignee (each only when given)."""
        ...

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        """Ask `users` (host logins) to review the MR/PR again; the signed-in user is skipped (one cannot
        review one's own). Returns the logins asked."""
        ...

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        """Open an issue with `title` and `body` (its description, markdown)."""
        ...

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        """Replace the issue's description."""
        ...

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None: ...

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None: ...

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None: ...

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        """Post `body` on the issue; returns the new comment's id."""
        ...

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        """Replace the text of comment `comment_id` on the issue."""
        ...

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        """The issue's title, body, state, labels and human comments; HostError when it is not an issue."""
        ...

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        """Branches of the repo already tied to the issue, open MRs/PRs that close it first (GitHub: PRs whose
        text closes it, branches linked under Development; GitLab: related open MRs, branches named
        `<number>-…`). Forks are left out: their branches cannot be pushed to."""
        ...

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        """Put issue `child` under issue `parent` (GitHub: a sub-issue; GitLab: a linked issue)."""
        ...

    def close_issue(self, project: HostProject, number: int) -> None:
        """Close the issue as completed."""
        ...

    def reopen_issue(self, project: HostProject, number: int) -> None:
        """Reopen a closed issue."""
        ...

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        """Remove the engine's status label (`agent:<status>`, old `limo:<status>`) from the issue."""
        ...

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]: ...


class RepoAccess(Protocol):
    def repo_access(self, project: HostProject) -> RepoPermissions:
        """What the configured token may do on the project's repo; HostError when it cannot see it."""
        ...


def unique_work(found: list[LinkedWork]) -> list[LinkedWork]:
    """One entry per branch, the first (an MR/PR before a bare branch)."""
    seen: dict[str, LinkedWork] = {}
    for work in found:
        seen.setdefault(work.branch, work)
    return list(seen.values())


def new_since(comments: list[ReviewComment], last_id: str | None) -> list[ReviewComment]:
    """The comments after `last_id`; all of them when it is unset or no longer listed."""
    ids = [c.id for c in comments]
    if not last_id or last_id not in ids:
        return list(comments)
    return comments[ids.index(last_id) + 1 :]


def host_reason(body: str) -> str:
    """The host's own reason in an error answer (GitLab `message`/`error`, GitHub `message`), cut to 200
    characters, as ": <reason>"; "" when the body has none. Never echoes headers, so no token leaks."""
    try:
        data = json.loads(body)
    except ValueError:
        return ""
    reason = data.get("message") or data.get("error") if isinstance(data, dict) else None
    if not reason:
        return ""
    text = reason if isinstance(reason, str) else json.dumps(reason)
    return f": {' '.join(text.split())[:200]}"
