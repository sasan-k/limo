import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from limo.hosts.ports import (
    OWN_MARKS,
    HostError,
    HostIssue,
    HostProject,
    IssueComment,
    IssueRef,
    LinkedWork,
    MergeRequestRef,
    MrChanges,
    MrStatus,
    RepoPermissions,
    ReviewComment,
)


@dataclass
class FakeIssue:
    title: str
    labels: list[str]
    comments: list[IssueComment] = field(default_factory=list)
    body: str = ""
    state: str = "open"
    # comment id -> who wrote it (else the signed-in user)
    authors: dict[str, str] = field(default_factory=dict)
    children: list[int] = field(default_factory=list)  # its sub-issues
    linked: list[LinkedWork] = field(default_factory=list)  # work already started on it


@dataclass
class FakeMr:
    branch: str
    base: str
    title: str
    git_url: str
    state: str = "open"
    approved: bool = False
    comments: list[ReviewComment] = field(default_factory=list)
    notes: list[ReviewComment] = field(default_factory=list)  # its discussion, Limo's replies included
    reviewers: list[str] = field(default_factory=list)
    description: str = ""
    labels: list[str] = field(default_factory=list)
    assignee: str | None = None
    ci: str = "none"  # the head commit's pipeline: none, running, success, failed
    ci_failed: tuple[str, ...] = ()
    auto_merge: bool = False


def _head(git_url: str, branch: str) -> str:
    out = subprocess.run(
        ["git", "ls-remote", git_url, f"refs/heads/{branch}"], capture_output=True, text=True
    )
    return out.stdout.split()[0] if out.stdout.strip() else ""


class FakeHost:
    """In-memory RepoHost. Test controls (approve, request_changes, merge) are not part of the port."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int | str]] = []
        self.mrs: dict[int, FakeMr] = {}
        self.issues: dict[int, FakeIssue] = {}
        self.fail_next: set[str] = set()
        self.can_push = True
        self.me = "dev"  # the signed-in user (Limo acts as them)

    def _check(self, name: str) -> None:
        if name in self.fail_next:
            self.fail_next.discard(name)
            raise HostError("fake failure")

    def repo_access(self, project: HostProject) -> RepoPermissions:
        self._check("repo_access")
        self.calls.append(("repo_access", project.git_url))
        return RepoPermissions(can_push=self.can_push)

    def open_merge_request(self, project: HostProject, branch: str, base: str, title: str) -> MergeRequestRef:
        self._check("open_merge_request")
        number = len(self.mrs) + 1
        self.mrs[number] = FakeMr(branch=branch, base=base, title=title, git_url=project.git_url)
        self.calls.append(("open_merge_request", branch))
        return MergeRequestRef(number=number, url=f"https://host.example/mr/{number}")

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        self._check("find_merge_request")
        self.calls.append(("find_merge_request", branch))
        found = [n for n, mr in self.mrs.items() if mr.branch == branch]
        return (
            MergeRequestRef(number=found[-1], url=f"https://host.example/mr/{found[-1]}") if found else None
        )

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        self._check("enable_auto_merge")
        self.calls.append(("enable_auto_merge", number))
        self.mrs[number].auto_merge = True
        return "on"

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus:
        self._check("merge_request_status")
        self.calls.append(("merge_request_status", number))
        mr = self.mrs[number]
        return MrStatus(
            state=mr.state,
            approved=mr.approved,
            change_requests=list(mr.comments),
            head_sha=_head(mr.git_url, mr.branch),
            ci=mr.ci,  # type: ignore[arg-type]
            ci_failed=mr.ci_failed,
            auto_merge=mr.auto_merge,
        )

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        self._check("retry_pipeline")
        self.calls.append(("retry_pipeline", number))
        mr = self.mrs[number]
        if mr.ci != "failed":
            return False
        mr.ci = "running"
        return True

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        self._check("merge_request_comments")
        self.calls.append(("merge_request_comments", number))
        return [n for n in self.mrs[number].notes if not n.body.startswith(OWN_MARKS)]

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        self._check("comment_merge_request")
        notes = self.mrs[number].notes
        notes.append(ReviewComment(id=f"n{len(notes) + 1}", body=body, author=self.me))
        self.calls.append(("comment_merge_request", number))

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        self._check("update_merge_request")
        mr = self.mrs[number]
        if changes.description is not None:
            mr.description = changes.description
        if changes.title:
            mr.title = changes.title
        mr.labels += [label for label in changes.labels if label not in mr.labels]
        if changes.assignee:
            mr.assignee = self.me if changes.assignee == "me" else changes.assignee
        if changes.state:
            mr.state = changes.state
        self.calls.append(("update_merge_request", number))

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        self._check("request_review")
        asked = [u for u in dict.fromkeys(users) if u and u != self.me]
        self.mrs[number].reviewers += [u for u in asked if u not in self.mrs[number].reviewers]
        self.calls.append(("request_review", ",".join(asked)))
        return asked

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        self._check("create_issue")
        number = len(self.issues) + 1
        self.issues[number] = FakeIssue(title=title, labels=[], body=body)
        self.calls.append(("create_issue", title))
        return IssueRef(number=number, url=f"https://host.example/issues/{number}")

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        self._check("set_issue_body")
        self.issues[number].body = body
        self.calls.append(("set_issue_body", number))

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None:
        self._check("set_issue_status")
        issue = self.issues[number]
        issue.labels = [label for label in issue.labels if not label.startswith(("agent:", "limo:"))]
        issue.labels.append(f"agent:{status}")
        self.calls.append(("set_issue_status", number))

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None:
        self._check("set_issue_title")
        self.issues[number].title = title
        self.calls.append(("set_issue_title", number))

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None:
        self._check("add_issue_label")
        issue = self.issues[number]
        if label not in issue.labels:
            issue.labels.append(label)
        self.calls.append(("add_issue_label", number))

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        self._check("comment_issue")
        issue = self.issues[number]
        cid = f"k{len(issue.comments) + 1}"
        issue.comments.append(IssueComment(cid, body, True))
        self.calls.append(("comment_issue", number))
        return cid

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        self._check("edit_issue_comment")
        issue = self.issues[number]
        issue.comments = [
            IssueComment(c.id, body, c.mine) if c.id == comment_id else c for c in issue.comments
        ]
        self.calls.append(("edit_issue_comment", number))

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        self._check("get_issue")
        self.calls.append(("get_issue", number))
        if number not in self.issues:
            raise HostError("fake: no such issue")
        issue = self.issues[number]
        return HostIssue(
            number=number,
            url=f"https://host.example/issues/{number}",
            title=issue.title,
            body=issue.body,
            state="open" if issue.state == "open" else "closed",
            labels=tuple(issue.labels),
            comments=tuple(
                ReviewComment(c.id, c.body, issue.authors.get(c.id, self.me))
                for c in issue.comments
                if not c.body.startswith(OWN_MARKS)
            ),
        )

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        self._check("linked_work")
        self.calls.append(("linked_work", number))
        return list(self.issues[number].linked)

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        self._check("add_sub_issue")
        self.issues[parent].children.append(child)
        self.calls.append(("add_sub_issue", f"{parent}<{child}"))

    def close_issue(self, project: HostProject, number: int) -> None:
        self._check("close_issue")
        self.issues[number].state = "closed"
        self.calls.append(("close_issue", number))

    def reopen_issue(self, project: HostProject, number: int) -> None:
        self._check("reopen_issue")
        self.issues[number].state = "open"
        self.calls.append(("reopen_issue", number))

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        self._check("clear_issue_status")
        issue = self.issues[number]
        issue.labels = [label for label in issue.labels if not label.startswith(("agent:", "limo:"))]
        self.calls.append(("clear_issue_status", number))

    def add_issue(self, title: str, body: str = "", labels: list[str] | None = None) -> int:
        """A human opens an issue on the host (test control)."""
        number = len(self.issues) + 1
        self.issues[number] = FakeIssue(title=title, labels=list(labels or []), body=body)
        return number

    def issue_reply(self, number: int, body: str, author: str) -> None:
        """A human comments on an issue (test control)."""
        issue = self.issues[number]
        cid = f"k{len(issue.comments) + 1}"
        issue.comments.append(IssueComment(cid, body, False))
        issue.authors[cid] = author

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]:
        self._check("issue_comments")
        self.calls.append(("issue_comments", number))
        return list(self.issues[number].comments)

    def reply(self, number: int, body: str) -> None:
        issue = self.issues[number]
        issue.comments.append(IssueComment(f"k{len(issue.comments) + 1}", body, False))

    def approve(self, number: int) -> None:
        self.mrs[number].approved = True

    def request_changes(self, number: int, body: str, author: str = "") -> None:
        mr = self.mrs[number]
        mr.comments.append(ReviewComment(id=f"c{len(mr.comments) + 1}", body=body, author=author))

    def edit_comment(self, number: int, comment_id: str, body: str) -> None:
        """A reviewer replaces its comment's text (same id, same place)."""
        mr = self.mrs[number]
        mr.comments = [ReviewComment(c.id, body, c.author) if c.id == comment_id else c for c in mr.comments]

    def comment(self, number: int, body: str, author: str = "rev") -> None:
        """A human comments on the MR's discussion."""
        notes = self.mrs[number].notes
        notes.append(ReviewComment(id=f"n{len(notes) + 1}", body=body, author=author))

    def merge(self, number: int) -> None:
        mr = self.mrs[number]
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "clone"
            subprocess.run(["git", "clone", mr.git_url, str(clone)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(clone), "checkout", mr.base], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(clone),
                    "-c",
                    "user.name=t",
                    "-c",
                    "user.email=t@t",
                    "merge",
                    "--no-ff",
                    f"origin/{mr.branch}",
                    "-m",
                    "merge",
                ],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(clone), "push", "origin", mr.base], check=True, capture_output=True
            )
        mr.state = "merged"
