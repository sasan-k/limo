from typing import Protocol

from limo.hosts.ports import (
    HostError,
    HostIssue,
    HostProject,
    IssueComment,
    IssueRef,
    LinkedWork,
    MergeRequestRef,
    MrChanges,
    MrStatus,
    RepoAccess,
    RepoHost,
    RepoPermissions,
    ReviewComment,
)


class Host(RepoHost, RepoAccess, Protocol):
    """A repo host adapter: merge requests and issues, plus the token's access check."""


class RoutedHost:
    def __init__(self, github: "Host", gitlab: "Host") -> None:
        self._hosts: dict[str, Host] = {"github": github, "gitlab": gitlab}

    def _pick(self, project: HostProject) -> "Host":
        host = self._hosts.get(project.kind)
        if host is None:
            raise HostError("unknown repo host")
        return host

    def repo_access(self, project: HostProject) -> RepoPermissions:
        return self._pick(project).repo_access(project)

    def open_merge_request(self, project: HostProject, branch: str, base: str, title: str) -> MergeRequestRef:
        return self._pick(project).open_merge_request(project, branch, base, title)

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        return self._pick(project).find_merge_request(project, branch)

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        return self._pick(project).enable_auto_merge(project, number)

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus:
        return self._pick(project).merge_request_status(project, number)

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        return self._pick(project).retry_pipeline(project, number)

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        return self._pick(project).merge_request_comments(project, number)

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        self._pick(project).comment_merge_request(project, number, body)

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        self._pick(project).update_merge_request(project, number, changes)

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        return self._pick(project).request_review(project, number, users)

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        return self._pick(project).create_issue(project, title, body)

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        self._pick(project).set_issue_body(project, number, body)

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None:
        self._pick(project).set_issue_status(project, number, status)

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None:
        self._pick(project).set_issue_title(project, number, title)

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None:
        self._pick(project).add_issue_label(project, number, label)

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        return self._pick(project).comment_issue(project, number, body)

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        self._pick(project).edit_issue_comment(project, number, comment_id, body)

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        return self._pick(project).get_issue(project, number)

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        return self._pick(project).linked_work(project, number)

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        self._pick(project).add_sub_issue(project, parent, child)

    def close_issue(self, project: HostProject, number: int) -> None:
        self._pick(project).close_issue(project, number)

    def reopen_issue(self, project: HostProject, number: int) -> None:
        self._pick(project).reopen_issue(project, number)

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        self._pick(project).clear_issue_status(project, number)

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]:
        return self._pick(project).issue_comments(project, number)
