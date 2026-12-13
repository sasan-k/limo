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
    RepoPermissions,
    ReviewComment,
)


class UnconfiguredHost:
    def open_merge_request(self, project: HostProject, branch: str, base: str, title: str) -> MergeRequestRef:
        raise HostError("repo host adapter not configured")

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        raise HostError("repo host adapter not configured")

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        raise HostError("repo host adapter not configured")

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus:
        raise HostError("repo host adapter not configured")

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        raise HostError("repo host adapter not configured")

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        raise HostError("repo host adapter not configured")

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        raise HostError("repo host adapter not configured")

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        raise HostError("repo host adapter not configured")

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        raise HostError("repo host adapter not configured")

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        raise HostError("repo host adapter not configured")

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        raise HostError("repo host adapter not configured")

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None:
        raise HostError("repo host adapter not configured")

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None:
        raise HostError("repo host adapter not configured")

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None:
        raise HostError("repo host adapter not configured")

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        raise HostError("repo host adapter not configured")

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        raise HostError("repo host adapter not configured")

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        raise HostError("repo host adapter not configured")

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        raise HostError("repo host adapter not configured")

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        raise HostError("repo host adapter not configured")

    def close_issue(self, project: HostProject, number: int) -> None:
        raise HostError("repo host adapter not configured")

    def reopen_issue(self, project: HostProject, number: int) -> None:
        raise HostError("repo host adapter not configured")

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        raise HostError("repo host adapter not configured")

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]:
        raise HostError("repo host adapter not configured")

    def repo_access(self, project: HostProject) -> RepoPermissions:
        raise HostError("repo host adapter not configured")
