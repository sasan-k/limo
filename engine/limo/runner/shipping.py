import logging
from pathlib import Path

from limo.common.errors import ExternalError
from limo.hosts.ports import HostError, HostProject, RepoHost, ReviewComment
from limo.hosts.repo import MergeRequestRepo, NewMr
from limo.projects.models import Project
from limo.requirements.paths import reports_dir
from limo.runner.models import PollResult
from limo.runner.tickets import TicketBoard, TicketRef
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import LINKED, TicketWorkspaces, ticket_branch

log = logging.getLogger(__name__)


def _new_since(comments: list[ReviewComment], last_review_id: str) -> list[ReviewComment]:
    if not last_review_id:
        return list(comments)
    ids = [c.id for c in comments]
    if last_review_id not in ids:
        return list(comments)
    return comments[ids.index(last_review_id) + 1 :]


def _write_review(workspace: Path, ticket: str, comments: list[ReviewComment]) -> None:
    reports = reports_dir(workspace)
    reports.mkdir(parents=True, exist_ok=True)
    k = len(list(reports.glob(f"{ticket}-review-*.md"))) + 1
    (reports / f"{ticket}-review-{k}.md").write_text("".join(f"- {c.body}\n" for c in comments))


class ShippingService:
    def __init__(
        self,
        git: GitOps,
        host: RepoHost,
        mrs: MergeRequestRepo,
        board: TicketBoard,
        worktrees: TicketWorkspaces,
    ) -> None:
        self._git = git
        self._worktrees = worktrees
        self._host = host
        self._mrs = mrs
        self._board = board

    def needs_ship(self, project_id: str, ticket: str) -> bool:
        mr = self._mrs.open_for_ticket(project_id, ticket)
        return mr is None or mr.needs_push

    def ship(self, project: Project, ticket: str) -> None:
        branch = ticket_branch(ticket)
        title = self._board.titles(Path(project.workspace), project.name).get(ticket, "")
        subject = f"{ticket}: {title}" if title else ticket
        try:
            workspace = self._worktrees.ensure(project, ticket)
            self._git.commit_and_push(workspace, branch, subject, LINKED)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is not None:
            self._mrs.set_needs_push(mr.id, False)
            return
        host_project = HostProject(project.name, project.git_url, project.host)
        try:
            ref = self._host.find_merge_request(host_project, branch)
            if ref is not None:  # opened by an earlier ship that failed before recording it
                self._mrs.add(NewMr(project.id, ticket, branch), ref)
                return
            ref = self._host.open_merge_request(host_project, branch, project.default_branch, subject)
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.add(NewMr(project.id, ticket, branch), ref)
        try:
            self._host.enable_auto_merge(host_project, ref.number)
        except HostError:  # e.g. auto-merge off in the repo: the MR stays open for a human to merge
            log.warning("auto-merge not enabled for %s MR %s", ticket, ref.number)

    def poll(self, project: Project) -> PollResult:
        workspace = Path(project.workspace)
        host_project = HostProject(project.name, project.git_url, project.host)
        merged: list[str] = []
        changes_requested: list[str] = []
        for mr in self._mrs.open_for(project.id):
            try:
                status = self._host.merge_request_status(host_project, mr.number)
            except HostError as e:
                raise ExternalError("host_error", "repo host call failed") from e
            ref = TicketRef(workspace, project.name, mr.ticket)
            if status.state == "merged":
                self._mrs.set_state(mr.id, "merged")
                self._board.set_status(ref, "done")
                merged.append(mr.ticket)
                continue
            new = _new_since(status.change_requests, mr.last_review_id)
            if not new:
                continue
            _write_review(workspace, mr.ticket, new)
            self._board.set_status(ref, "todo")
            self._mrs.set_review(mr.id, new[-1].id, True)
            changes_requested.append(mr.ticket)
        return PollResult(merged=merged, changes_requested=changes_requested)
