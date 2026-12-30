"""Merge requests for generated artifacts: opened from the UI, their state read back from the host."""

import logging
from dataclasses import dataclass

from limo.artifacts.repo import ArtifactBranch, ArtifactBranchRepo
from limo.artifacts.todos import ReviewTodo, ReviewTodoRepo, TodoSubject
from limo.common.errors import Conflict, ExternalError, NotFound
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, MrChanges, RepoHost, ReviewComment, new_since
from limo.inbox.models import InboxItem
from limo.projects.models import Project, Repo
from limo.projects.reviewers import ReviewerRepo
from limo.projects.ticket_repos import ProjectRepos

log = logging.getLogger(__name__)


def _subject(record: ArtifactBranch) -> TodoSubject:
    return TodoSubject(record.project_id, record.repo, record.subject)


def _host_project(repo: Repo) -> HostProject:
    return HostProject(repo.name, repo.git_url, repo.host)


@dataclass(frozen=True)
class ReviewStores:
    branches: ArtifactBranchRepo
    todos: ReviewTodoRepo
    reviewers: ReviewerRepo  # set per repo in Settings


class ArtifactReviews:
    def __init__(self, stores: ReviewStores, host: RepoHost, repos: ProjectRepos) -> None:
        self._branches = stores.branches
        self._todos = stores.todos
        self._reviewers = stores.reviewers
        self._host = host
        self._repos = repos

    def refresh(self, repo: Repo, record: ArtifactBranch) -> ArtifactBranch:
        """The record with its MR's state as the host has it now (merged or closed end the review)."""
        if record.state == "merged" or record.mr_number is None:
            return record
        try:
            status = self._host.merge_request_status(_host_project(repo), record.mr_number)
        except HostError as e:
            log.warning("MR %s of %s: state unknown: %s", record.mr_number, record.branch, e)
            return record
        if status.state != record.state:
            self._branches.set_state(record.id, status.state)
            record = self._branches.latest(record.project_id, record.repo, record.subject) or record
        return record

    def poll(self, project: Project) -> None:
        """Read back every open artifact MR of the project (the runner's host poll)."""
        for record in self._branches.unmerged(project.id):
            if record.state == "open" and record.mr_number is not None:
                self.refresh(self._repos.get(project, record.repo), record)

    def open_mr(self, repo: Repo, record: ArtifactBranch, title: str) -> ArtifactBranch:
        """The branch's MR/PR into the repo's default branch: an open one already there, else a new one."""
        if record.pushed_at is None:
            raise Conflict("branch_not_pushed", f"{record.branch} is not pushed yet")
        target = _host_project(repo)
        try:
            found = self._host.find_merge_request(target, record.branch)
            if found is not None and self._host.merge_request_status(target, found.number).state != "open":
                found = None
            ref = found or self._host.open_merge_request(target, record.branch, repo.default_branch, title)
        except HostError as e:
            raise ExternalError("host_error", f"could not open the merge request: {e}") from e
        self._branches.set_mr(record.id, ref.number, ref.url)
        return self._branches.latest(record.project_id, record.repo, record.subject) or record

    def feedback(self, repo: Repo, record: ArtifactBranch) -> list[ReviewComment]:
        """MR comments no feedback run has handled yet (none without an open MR, or if the host fails)."""
        if record.state != "open" or record.mr_number is None:
            return []
        try:
            comments = self._host.merge_request_comments(_host_project(repo), record.mr_number)
        except HostError as e:
            log.warning("MR %s of %s: comments unknown: %s", record.mr_number, record.branch, e)
            return []
        return new_since(comments, record.last_comment_id)

    def authors_upto(self, repo: Repo, record: ArtifactBranch, upto: str | None) -> list[str]:
        """Who wrote the MR comments not handled yet, up to `upto` (the ones a feedback run took)."""
        comments = self.feedback(repo, record)
        ids = [c.id for c in comments]
        taken = comments[: ids.index(upto) + 1] if upto in ids else []
        return list(dict.fromkeys(c.author for c in taken if c.author))

    def ask_review(self, repo: Repo, record: ArtifactBranch, users: list[str]) -> list[str]:
        """Ask the repo's reviewers from Settings to review the MR again; only with no reviewers set, `users`
        (the commenters). The signed-in user is skipped; the logins asked."""
        users = self._reviewers.get(record.project_id, record.repo) or list(dict.fromkeys(users))
        if record.mr_number is None or not users:
            return []
        try:
            return self._host.request_review(_host_project(repo), record.mr_number, users)
        except HostError as e:
            log.warning("MR %s of %s: review not requested: %s", record.mr_number, record.branch, e)
            return []

    def update_mr(self, repo: Repo, record: ArtifactBranch, changes: MrChanges) -> str | None:
        """Set the MR settings a feedback run asked for; the host's refusal, if any."""
        if record.mr_number is None:
            return "the MR is not open yet"
        try:
            self._host.update_merge_request(_host_project(repo), record.mr_number, changes)
        except HostError as e:
            log.warning("MR %s of %s: settings not changed: %s", record.mr_number, record.branch, e)
            return str(e)
        return None

    def leave_todos(self, record: ArtifactBranch, bodies: list[str]) -> None:
        """What only the human can do: on the page and in the Inbox until marked done."""
        if bodies:
            self._todos.add(_subject(record), bodies, record.mr_url)

    def todos(self, record: ArtifactBranch) -> list[ReviewTodo]:
        return self._todos.open_for(_subject(record))

    def todo_items(self) -> list[InboxItem]:
        return [
            InboxItem(
                id=t.id,
                project=t.project,
                repo=t.repo,
                subject=t.subject,
                ticket=t.subject if t.subject.startswith("TKT-") else None,  # a fix pass's ❓ item
                kind="todo",
                reason=t.body,
                created_at=t.created_at,
                link=t.link,
            )
            for t in self._todos.open_all()
        ]

    def close_for(self, project_id: str, tickets: set[str]) -> None:
        """Close the open to-dos of these (finished) tickets."""
        self._todos.close_subjects(project_id, tickets)

    def is_todo(self, todo_id: str) -> bool:
        return self._todos.is_open(todo_id)

    def done(self, todo_id: str) -> None:
        if not self._todos.is_open(todo_id):
            raise NotFound("todo_not_found", f"to-do {todo_id} not found or already done")
        self._todos.done(todo_id)

    def handled(self, record: ArtifactBranch, comment_id: str) -> None:
        self._branches.set_last_comment(record.id, comment_id)

    def reply(self, repo: Repo, record: ArtifactBranch, body: str) -> None:
        """Post `body` on the branch's MR as Limo (marked, so it is never read back as feedback)."""
        if record.mr_number is None:
            return
        try:
            self._host.comment_merge_request(_host_project(repo), record.mr_number, f"{LIMO_MARK}\n{body}")
        except HostError as e:
            log.warning("MR %s of %s: reply not posted: %s", record.mr_number, record.branch, e)

    def unmerged_requirements(self, project: Project) -> set[str]:
        """Requirement documents whose files are not merged yet: their tickets wait."""
        return {r.subject for r in self._branches.unmerged(project.id) if r.subject.startswith("RQ-")}
