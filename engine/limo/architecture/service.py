"""The Architecture page: start an architecture run, publish its `context/` changes straight to the default
branch, and read the snapshot and its git history from that branch."""

import logging
import re
import threading
from pathlib import Path

from limo.agents.architecture_context import run_mode, run_repo
from limo.agents.models import Run, RunIn
from limo.agents.service import RunService
from limo.architecture.models import (
    ArchitectureOverview,
    ArchitectureRunIn,
    ContextDiff,
    ContextDoc,
    ContextFile,
    ContextGroup,
    ContextVersion,
)
from limo.common.errors import Conflict, ExternalError, NotFound
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.requirements.models import SpecRun
from limo.vcs.git import GitError, GitOps

CONTEXT = "context"
RULES = ("code-rules.md", "security.md", "performance.md")
ADR_STATUS = re.compile(r"^status: ([a-z]+)", re.M)
ADR_FILE = re.compile(r"^adr/ADR-(\d+)\.md$")
RUNS_SHOWN = 5
HISTORY_LIMIT = 50

log = logging.getLogger(__name__)


def _group(name: str) -> ContextGroup:
    if name.startswith("adr/"):
        return "decisions"
    if name == "questions.md":
        return "questions"
    return "rules" if name in RULES else "snapshot"


def _order(name: str) -> tuple[int, int, str]:
    groups = ("snapshot", "rules", "decisions", "questions")
    adr = ADR_FILE.match(name)
    first = name in ("INDEX.md", "adr/INDEX.md")
    return groups.index(_group(name)), 0 if first else int(adr.group(1)) if adr else 1, name


class ArchitectureService:
    def __init__(
        self,
        projects: ProjectRepo,
        runs: RunService,
        git: GitOps,
        workspace_lock: threading.RLock,
        repos: ProjectRepos,
    ) -> None:
        self._projects = projects
        self._repos = repos
        self._runs = runs
        self._git = git
        self._lock = workspace_lock
        runs.after_success("architecture", self._publish)

    # ---------- the three buttons ----------
    def start(self, project_name: str, data: ArchitectureRunIn, repo: str | None = None) -> Run:
        project = self._project(project_name, repo)
        stack = (data.stack or "").strip() or None
        with self._lock:
            blocked = self._blocked(project)
            if blocked is not None:
                raise Conflict("architecture_blocked", blocked)
            try:
                self._git.checkout_latest(Path(project.workspace), project.default_branch)
            except GitError as e:
                raise ExternalError("git_failed", "could not check out the default branch") from e
            args = data.mode if project.name == project_name else f"{data.mode} repo={project.name}"
            return self._runs.start(project_name, RunIn(agent="architecture", args=args, note=stack))

    def push(self, project_name: str, repo: str | None = None) -> ArchitectureOverview:
        """Push again: context commits that a failed push left on the local default branch."""
        project = self._project(project_name, repo)
        with self._lock:
            if self._runs.active_count() > 0:
                raise Conflict("architecture_blocked", "a run is in progress")
            try:
                self._git.push_latest(Path(project.workspace), project.default_branch)
            except GitError as e:
                raise ExternalError("git_failed", f"push failed: {e}") from e
        return self.overview(project_name, repo)

    def _publish(self, run: Run) -> str | None:
        """After a successful run: commit `context/` and push it to the default branch, no approval."""
        if self._projects.get_by_name(run.project) is None:
            return f"project not found: {run.project}"
        project = self._project(run.project, run_repo(run.args))
        with self._lock:  # the runner must not switch branches mid-publish
            return self._commit_and_push(project, run_mode(run.args))

    def _commit_and_push(self, project: Project, mode: str) -> str | None:
        workspace = Path(project.workspace)
        error: str | None = None
        try:
            committed = self._git.commit_dir(workspace, CONTEXT, f"architecture: {mode}")
        except GitError as e:
            committed, error = False, f"commit failed: {e}"
        try:
            self._git.reset_workspace(workspace)  # nothing but context/ leaves an architecture run
        except GitError as e:
            log.warning("workspace reset failed for %s: %s", project.name, e)
        if error is not None or not committed:
            return error
        try:
            self._git.push_latest(workspace, project.default_branch)
        except GitError as e:
            return f"push failed: {e}"
        return None

    # ---------- reading ----------
    def overview(self, project_name: str, repo: str | None = None) -> ArchitectureOverview:
        project = self._project(project_name, repo)
        workspace = Path(project.workspace)
        with self._lock:
            try:
                self._git.fetch(workspace)
            except GitError as e:
                log.warning("fetch failed for %s: %s", project.name, e)
        mine = repo if project.name != project_name else None
        recent = self._runs.runs_for_agent(project.id, "architecture", RUNS_SHOWN * 4)
        runs = [
            SpecRun(run=run, calls=self._runs.tool_calls(run.id))
            for run in [r for r in recent if run_repo(r.args) == mine][:RUNS_SHOWN]
        ]
        return ArchitectureOverview(
            branch=project.default_branch,
            files=self._files(project),
            runs=runs,
            blocked=self._blocked(project),
            unpushed=self._git.ahead(workspace, project.default_branch),
        )

    def file(self, project_name: str, path: str, repo: str | None = None) -> ContextDoc:
        project = self._project(project_name, repo)
        content = self._git.show_file(Path(project.workspace), self._ref(project), path)
        if content is None:
            raise NotFound("file_not_found", f"{path} is not on {project.default_branch}")
        return ContextDoc(path=path, content=content)

    def history(self, project_name: str, path: str, repo: str | None = None) -> list[ContextVersion]:
        project = self._project(project_name, repo)
        try:
            versions = self._git.file_versions(
                Path(project.workspace), path, HISTORY_LIMIT, self._ref(project)
            )
        except GitError as e:
            raise ExternalError("git_failed", "history unavailable") from e
        return [ContextVersion(version=v.version, saved_at=v.saved_at, message=v.message) for v in versions]

    def diff(self, project_name: str, path: str, version: str, repo: str | None = None) -> ContextDiff:
        project = self._project(project_name, repo)
        try:
            diff = self._git.file_diff(Path(project.workspace), version, path)
        except GitError as e:
            raise NotFound("version_not_found", f"version {version} not found") from e
        return ContextDiff(version=version, diff=diff)

    # ---------- helpers ----------
    def _files(self, project: Project) -> list[ContextFile]:
        workspace = Path(project.workspace)
        ref = self._ref(project)
        try:
            paths = self._git.tree_files(workspace, ref, f"{CONTEXT}/")
        except GitError:
            return []
        names = sorted((p.removeprefix(f"{CONTEXT}/") for p in paths if p.endswith(".md")), key=_order)
        files: list[ContextFile] = []
        for name in names:
            status = None
            if ADR_FILE.match(name):
                text = self._git.show_file(workspace, ref, f"{CONTEXT}/{name}") or ""
                found = ADR_STATUS.search(text)
                status = found.group(1) if found else None
            files.append(ContextFile(path=f"{CONTEXT}/{name}", group=_group(name), status=status))
        return files

    def _blocked(self, project: Project) -> str | None:
        """Why no architecture run can start now, or None."""
        if self._runs.active_count() > 0:
            return "a run is in progress"
        workspace = Path(project.workspace)
        try:
            dirty = self._git.dirty_paths(workspace)
        except GitError as e:
            return f"git: {e}"
        if dirty:
            return f"ticket work in progress in the workspace ({len(dirty)} uncommitted files)"
        if self._git.ahead(workspace, project.default_branch) > 0:
            return "context changes are not pushed yet; push them first"
        return None

    def _ref(self, project: Project) -> str:
        return f"origin/{project.default_branch}"

    def _project(self, name: str, repo: str | None = None) -> Project:
        """The project, or with `repo` the project as seen from that repo: its name, URL, workspace and
        default branch (same id, so runs stay the project's)."""
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        if repo is None or repo == project.name:
            return project
        found = self._repos.get(project, repo)
        fields = ("name", "git_url", "host", "default_branch", "workspace")
        return project.model_copy(update={f: getattr(found, f) for f in fields})
