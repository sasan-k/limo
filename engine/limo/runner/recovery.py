import logging
from pathlib import Path

from limo.agents.repo import RunRepo
from limo.projects.repo import ProjectRepo
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import ticket_workspace


class RecoveryService:
    """On startup, interrupt runs left running and drop their half-done code changes: in the ticket's
    worktree, or in the project workspace for a run without one."""

    def __init__(self, runs: RunRepo, projects: ProjectRepo, git: GitOps, tickets_root: Path) -> None:
        self._runs = runs
        self._projects = projects
        self._git = git
        self._tickets_root = tickets_root

    def recover(self) -> int:
        active = self._runs.active_runs()
        targets: set[tuple[str, Path]] = set()
        for run_id, project_id, ticket in active:
            self._runs.interrupt(run_id)
            project = self._projects.get_by_id(project_id)
            if project is None:
                continue
            worktree = ticket_workspace(self._tickets_root, project.name, ticket) if ticket else None
            path = worktree if worktree is not None and worktree.is_dir() else Path(project.workspace)
            targets.add((project.name, path))
        for name, path in sorted(targets):
            if not path.is_dir():
                continue
            try:
                self._git.reset_workspace(path)
            except (GitError, OSError) as e:
                logging.getLogger(__name__).warning("workspace reset failed for %s: %s", name, e)
        return len(active)
