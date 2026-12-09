import logging
import shutil
from pathlib import Path

from limo.projects.models import Project
from limo.projects.ticket_repos import ProjectRepos
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import VIEW_MARKER, WORK, ticket_workspace, worktree_repo

__all__ = ["VIEW_MARKER", "PlanViews"]

log = logging.getLogger(__name__)
LATEST = ".latest"  # per project: one checkout of each repo's latest default branch, shared by its views


class PlanViews:
    """A multi-repo plan works in a view: a dir with `work` (the shared work/ dir) and one link per repo,
    named as the repo, to the ticket's worktree when it is in that repo, else to a checkout of origin's latest
    default branch (`<root>/<project>/.latest/<repo>`): the clone itself may be behind, changed or on another
    branch, and a plan must never read old code."""

    def __init__(
        self, root: Path, tickets_root: Path, repos: ProjectRepos, git: GitOps | None = None
    ) -> None:
        self._root = root
        self._tickets_root = tickets_root
        self._repos = repos
        self._git = git

    def path(self, project: Project, ticket: str) -> Path:
        return self._root / project.name / ticket

    def prepare(self, project: Project, ticket: str) -> Path:
        """(Re)build the ticket's view and return it."""
        view = self.path(project, ticket)
        if view.is_dir():
            shutil.rmtree(view)  # only links and the marker: never follows them
        view.mkdir(parents=True)
        (view / VIEW_MARKER).write_text("plan view: links to work/ and to each repo\n")
        worktree = ticket_workspace(self._tickets_root, project.name, ticket)
        made_from = worktree_repo(worktree)
        for repo in self._repos.all(project):
            source = Path(repo.workspace)
            if made_from is not None and made_from.resolve() == source.resolve():
                source = worktree
            else:
                source = self._latest(project, source, repo.name, repo.default_branch)
            (view / repo.name).symlink_to(source, target_is_directory=True)
        shared = Path(project.workspace) / WORK
        shared.mkdir(exist_ok=True)
        (view / WORK).symlink_to(shared, target_is_directory=True)
        return view

    def _latest(self, project: Project, clone: Path, name: str, base: str) -> Path:
        """The repo's latest default branch; the clone as it is when that cannot be checked out (offline,
        no commits yet), with a warning."""
        if self._git is None:
            return clone
        path = self._root / project.name / LATEST / name
        try:
            self._git.snapshot(clone, path, base)
        except GitError as e:
            log.warning("%s: plan reads the clone as it is, not origin/%s: %s", name, base, e)
            return clone
        return path

    def exists(self, project: Project, ticket: str) -> bool:
        return (self.path(project, ticket) / VIEW_MARKER).is_file()
