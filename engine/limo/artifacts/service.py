"""Merge requests for generated artifacts: opened from the UI, their state read back from the host."""

import logging

from limo.artifacts.repo import ArtifactBranch, ArtifactBranchRepo
from limo.common.errors import Conflict, ExternalError
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, RepoHost, ReviewComment, new_since
from limo.projects.models import Project, Repo
from limo.projects.ticket_repos import ProjectRepos

log = logging.getLogger(__name__)


def _host_project(repo: Repo) -> HostProject:
    return HostProject(repo.name, repo.git_url, repo.host)


class ArtifactReviews:
    def __init__(self, branches: ArtifactBranchRepo, host: RepoHost, repos: ProjectRepos) -> None:
        self._branches = branches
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
        """Ask `users` to review the MR again (the signed-in user is skipped); the logins asked."""
        if record.mr_number is None or not users:
            return []
        try:
            return self._host.request_review(_host_project(repo), record.mr_number, users)
        except HostError as e:
            log.warning("MR %s of %s: review not requested: %s", record.mr_number, record.branch, e)
            return []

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
