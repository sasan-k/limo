import logging
from pathlib import Path

from limo.common.errors import ExternalError
from limo.hosts.ports import HostError, HostProject, RepoHost, ReviewComment
from limo.hosts.repo import MergeRequestRepo, NewMr
from limo.projects.models import Project
from limo.requirements.paths import plan_rel, reports_dir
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


def ticket_files(workspace: Path, ticket: str) -> dict[str, Path]:
    """The ticket's plan and stage reports from the shared work/ dir: they ship in its MR/PR."""
    plan = workspace / plan_rel(ticket)
    files = {plan_rel(ticket): plan} if plan.is_file() else {}
    reports = reports_dir(workspace)
    for report in sorted(reports.glob(f"{ticket}-*.md")) if reports.is_dir() else []:
        files[report.relative_to(workspace).as_posix()] = report
    return files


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

    def _host_project(self, project: Project, ticket: str) -> tuple[HostProject, str]:
        """The ticket's repo on its host, and that repo's default branch (the MR/PR base)."""
        repo = self._worktrees.repo(project, ticket)
        return HostProject(project.name, repo.git_url, repo.host), repo.default_branch

    def ship(self, project: Project, ticket: str, waiting: bool = False) -> None:
        """Commit and push the ticket's branch and open its MR/PR on the ticket's repo. `waiting`: a
        depends_on ticket is not done yet, so auto-merge is turned on later (release_auto_merge)."""
        branch = ticket_branch(ticket)
        title = self._board.titles(Path(project.workspace), project.name).get(ticket, "")
        subject = f"{ticket}: {title}" if title else ticket
        try:
            workspace = self._worktrees.ensure(project, ticket)
            files = ticket_files(Path(project.workspace), ticket)
            self._git.commit_and_push(workspace, branch, subject, LINKED, files)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is not None:
            self._mrs.set_needs_push(mr.id, False)
            return
        host_project, base = self._host_project(project, ticket)
        try:
            ref = self._host.find_merge_request(host_project, branch)
            if ref is None:
                ref = self._host.open_merge_request(host_project, branch, base, subject)
                opened = True
            else:  # opened by an earlier ship that failed before recording it
                opened = False
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.add(NewMr(project.id, ticket, branch), ref)
        if not opened:
            return
        if waiting:
            mr = self._mrs.open_for_ticket(project.id, ticket)
            if mr is not None:
                self._mrs.set_auto_merge_pending(mr.id, True)
            return
        self._auto_merge(host_project, ticket, ref.number)

    def _auto_merge(self, host_project: HostProject, ticket: str, number: int) -> None:
        try:
            self._host.enable_auto_merge(host_project, number)
        except HostError:  # e.g. auto-merge off in the repo: the MR stays open for a human to merge
            log.warning("auto-merge not enabled for %s MR %s", ticket, number)

    def release_auto_merge(self, project: Project, unblocked: set[str]) -> None:
        """Turn auto-merge on for MRs/PRs that waited on depends_on tickets which are now all done."""
        for mr in self._mrs.open_for(project.id):
            if mr.auto_merge_pending and mr.ticket in unblocked:
                host_project, _ = self._host_project(project, mr.ticket)
                self._auto_merge(host_project, mr.ticket, mr.number)
                self._mrs.set_auto_merge_pending(mr.id, False)

    def poll(self, project: Project) -> PollResult:
        workspace = Path(project.workspace)
        merged: list[str] = []
        changes_requested: list[str] = []
        for mr in self._mrs.open_for(project.id):
            host_project, _ = self._host_project(project, mr.ticket)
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
