import shutil
from pathlib import Path

from limo.projects.models import Project
from limo.projects.ticket_repos import ProjectRepos
from limo.vcs.worktrees import VIEW_MARKER, WORK, ticket_workspace, worktree_repo

__all__ = ["VIEW_MARKER", "PlanViews"]


class PlanViews:
    """A multi-repo plan works in a view: a dir with `work` (the shared work/ dir) and one link per repo,
    named as the repo, to the ticket's worktree when it is in that repo, else to the repo's workspace."""

    def __init__(self, root: Path, tickets_root: Path, repos: ProjectRepos) -> None:
        self._root = root
        self._tickets_root = tickets_root
        self._repos = repos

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
            (view / repo.name).symlink_to(source, target_is_directory=True)
        shared = Path(project.workspace) / WORK
        shared.mkdir(exist_ok=True)
        (view / WORK).symlink_to(shared, target_is_directory=True)
        return view

    def exists(self, project: Project, ticket: str) -> bool:
        return (self.path(project, ticket) / VIEW_MARKER).is_file()
