import shutil
import threading
from pathlib import Path
from typing import Protocol

from limo.common.errors import Conflict, ExternalError, NotFound, Unprocessable
from limo.hosts.ports import HostError, HostProject, RepoAccess
from limo.projects.models import ConnectionCheck, ConnectionReport, DefaultBranchBody, Project, SyncResult
from limo.projects.repo import ProjectRepo
from limo.vcs.git import GitError, GitOps


class ActiveRuns(Protocol):
    def active_runs(self) -> list[tuple[str, str, str | None]]:
        """(run id, project id, ticket) of every queued or running run."""
        ...


class ProjectAdmin:
    """Repo settings of a project: check its connection, sync its workspace, change its default branch,
    remove it. Workspace changes hold the workspace lock and are refused while the project has a run."""

    def __init__(  # noqa: PLR0913
        self,
        repo: ProjectRepo,
        git: GitOps,
        host: RepoAccess,
        runs: ActiveRuns,
        lock: threading.RLock,
        tickets_dir: Path,
    ) -> None:
        self._repo = repo
        self._git = git
        self._host = host
        self._runs = runs
        self._lock = lock
        self._tickets_dir = tickets_dir

    def connection(self, name: str) -> ConnectionReport:
        project = self._get(name)
        checks = [self._check_git(project), *self._check_host(project)]
        return ConnectionReport(ok=all(c.ok for c in checks), checks=checks)

    def sync(self, name: str) -> SyncResult:
        with self._lock:
            project = self._idle(name)
            workspace = Path(project.workspace)
            try:
                self._git.fetch(workspace)
                if self._git.current_branch(workspace) != project.default_branch:
                    raise Conflict("workspace_off_branch", f"workspace is not on {project.default_branch}")
                self._clean(workspace)
                pulled = self._git.behind_count(workspace, project.default_branch) or 0
                if not self._git.fast_forward(workspace, project.default_branch):
                    raise Conflict("not_fast_forward", "workspace has commits that are not on origin")
            except GitError as e:
                raise ExternalError("git_failed", "could not sync the workspace with origin") from e
        return SyncResult(default_branch=project.default_branch, pulled=pulled)

    def set_default_branch(self, name: str, body: DefaultBranchBody) -> Project:
        with self._lock:
            project = self._idle(name)
            workspace = Path(project.workspace)
            try:
                if not self._git.remote_has_branch(workspace, body.branch):
                    raise Unprocessable("branch_not_found", f"origin has no branch {body.branch}")
                self._clean(workspace)
                self._git.checkout_latest(workspace, body.branch)
            except GitError as e:
                raise ExternalError("git_failed", f"could not check out {body.branch}") from e
            self._repo.set_default_branch(name, body.branch)
        return self._get(name)

    def remove(self, name: str) -> None:
        with self._lock:
            project = self._idle(name)
            self._repo.delete(project.id)
            shutil.rmtree(self._tickets_dir / project.name, ignore_errors=True)
            shutil.rmtree(project.workspace, ignore_errors=True)

    def _get(self, name: str) -> Project:
        project = self._repo.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _idle(self, name: str) -> Project:
        project = self._get(name)
        if any(project_id == project.id for _, project_id, _ in self._runs.active_runs()):
            raise Conflict("project_busy", f"an agent is running on {name}; try again when it ends")
        return project

    def _clean(self, workspace: Path) -> None:
        if self._git.changed_tracked(workspace):
            raise Conflict("workspace_dirty", "the workspace has uncommitted changes")

    def _check_git(self, project: Project) -> ConnectionCheck:
        try:
            found = self._git.remote_has_branch(Path(project.workspace), project.default_branch)
        except GitError:
            return ConnectionCheck(name="git", ok=False, detail="git could not reach origin")
        detail = "origin answers" if found else f"origin has no branch {project.default_branch}"
        return ConnectionCheck(name="git", ok=found, detail=detail)

    def _check_host(self, project: Project) -> list[ConnectionCheck]:
        try:
            access = self._host.repo_access(HostProject(project.name, project.git_url, project.host))
        except HostError as e:
            return [
                ConnectionCheck(name="host", ok=False, detail=str(e)),
                ConnectionCheck(name="push", ok=False, detail="unknown until the host API answers"),
            ]
        push = "the token may push and open merge requests" if access.can_push else "the token is read-only"
        return [
            ConnectionCheck(name="host", ok=True, detail=f"{project.host} API sees the repo"),
            ConnectionCheck(name="push", ok=access.can_push, detail=push),
        ]
