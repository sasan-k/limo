import shutil
from pathlib import Path

from limo.projects.models import Project
from limo.vcs.git import GitOps

WORK = "work"
# Installed dependencies a fresh checkout lacks; linked from the project workspace when it has them.
DEPENDENCY_DIRS = ("node_modules", "ui/node_modules")
# Links in a worktree that are never committed.
LINKED = (WORK, *DEPENDENCY_DIRS)
# Kept when a worktree is reset for a full rebuild: the links, and ADR records the plan wrote.
KEEP_ON_RESET = (*LINKED, "context/adr")


def ticket_workspace(root: Path, project: str, ticket: str) -> Path:
    """Where a ticket's worktree lives: `<root>/<project>/<ticket>`."""
    return root / project / ticket


def stage_workspace(root: Path | None, project: Project, agent: str, ticket: str | None) -> Path:
    """Where a run works: a ticket's stages in its worktree once the runner made it; spec, architecture
    and a ticket without a worktree yet in the project workspace."""
    if root is not None and ticket is not None and agent not in ("spec", "architecture"):
        path = ticket_workspace(root, project.name, ticket)
        if path.is_dir():
            return path
    return Path(project.workspace)


def ticket_branch(ticket: str) -> str:
    return f"limo/{ticket}"


class TicketWorkspaces:
    """One git worktree per ticket, on branch `limo/<ticket>` from the project's default branch, so tickets
    never share uncommitted code. Its `work/` is a link to the project's shared work/ dir (requirements,
    plans, reports), and installed dependencies (`DEPENDENCY_DIRS`) link to the workspace's, so tools like
    tsc and eslint run there. Removed once the ticket is done or abandoned."""

    def __init__(self, git: GitOps, root: Path) -> None:
        self._git = git
        self._root = root

    def path(self, project: Project, ticket: str) -> Path:
        return ticket_workspace(self._root, project.name, ticket)

    def ensure(self, project: Project, ticket: str) -> Path:
        """The ticket's worktree, created on first use; dependency links are refreshed on every call."""
        path = self.path(project, ticket)
        repo = Path(project.workspace)
        if not path.is_dir():
            self._create(repo, path, ticket, project.default_branch)
        _link_dependencies(repo, path)
        return path

    def _create(self, repo: Path, path: Path, ticket: str, base: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._git.add_worktree(repo, path, ticket_branch(ticket), base)
        link = path / WORK
        if link.is_dir() and not link.is_symlink():
            shutil.rmtree(link)  # the checkout's copy of tracked work/ files; the shared dir is the source
        if not link.is_symlink():
            (repo / WORK).mkdir(exist_ok=True)
            link.symlink_to(repo / WORK, target_is_directory=True)

    def catch_up(self, project: Project, ticket: str) -> bool:
        """Merge the latest default branch into the ticket's branch when it is behind, no tracked file has
        uncommitted changes (untracked ones, like the dependency links, do not block it) and the merge is
        clean; else leave it as is. The work/ link hides tracked work/ files,
        which git would see as deleted, so they are checked out for the merge and the link put back."""
        path = self.path(project, ticket)
        base = project.default_branch
        if not path.is_dir() or not self._git.behind(path, base) or self._git.changed_tracked(path):
            return False
        link = path / WORK
        if link.is_symlink():
            link.unlink()
        try:
            if self._git.has_tracked(path, WORK):
                self._git.restore(path, WORK)
            return self._git.merge_clean(path, base)
        finally:
            if link.is_dir() and not link.is_symlink():
                shutil.rmtree(link)
            link.symlink_to(Path(project.workspace) / WORK, target_is_directory=True)

    def freshness(self, project: Project, ticket: str) -> str | None:
        """One line on how the ticket's branch stands against the default branch; None without a worktree."""
        path = self.path(project, ticket)
        if not path.is_dir():
            return None
        base = project.default_branch
        behind = self._git.behind_count(path, base)
        branch = ticket_branch(ticket)
        if behind is None:
            return f"{branch}: not compared with origin/{base}"
        if behind == 0:
            return f"{branch}: up to date with origin/{base}"
        return (
            f"{branch}: {behind} commits behind origin/{base} (merge not clean or code uncommitted):"
            " code merged on the default branch since may be missing from this checkout"
        )

    def reset(self, project: Project, ticket: str) -> None:
        """Drop the worktree's uncommitted code (left by earlier build tries) so a full rebuild starts from
        the branch; committed work, work/, ADR records and dependency links stay."""
        path = self.path(project, ticket)
        if path.is_dir():
            self._git.reset_workspace(path, KEEP_ON_RESET)
            _link_dependencies(Path(project.workspace), path)

    def remove(self, project: Project, ticket: str) -> None:
        path = self.path(project, ticket)
        if not path.is_dir():
            return
        for name in LINKED:  # unlink first: removing the worktree must never reach the shared dirs
            if (path / name).is_symlink():
                (path / name).unlink()
        self._git.remove_worktree(Path(project.workspace), path)

    def tickets(self, project: Project) -> list[str]:
        """Tickets that have a worktree."""
        base = self._root / project.name
        return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def _link_dependencies(repo: Path, path: Path) -> None:
    for name in DEPENDENCY_DIRS:
        source, link = repo / name, path / name
        if source.is_dir() and not link.exists() and not link.is_symlink() and link.parent.is_dir():
            link.symlink_to(source, target_is_directory=True)
