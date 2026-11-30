import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from limo.common.errors import Conflict, ExternalError, NotFound
from limo.executor.ports import Executor, ExecutorError
from limo.projects.models import ApprovalModeBody, Project, ProjectIn
from limo.projects.repo import ProjectRepo


class ProjectService:
    def __init__(self, repo: ProjectRepo, executor: Executor, workspaces: Path, timeout_s: float) -> None:
        self._repo = repo
        self._executor = executor
        self._workspaces = workspaces
        self._timeout_s = timeout_s

    def list(self) -> list[Project]:
        return self._repo.list_all()

    def approval_mode(self, name: str) -> ApprovalModeBody:
        project = self._repo.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return ApprovalModeBody(approval_mode=project.approval_mode)

    def set_approval_mode(self, name: str, body: ApprovalModeBody) -> ApprovalModeBody:
        if self._repo.get_by_name(name) is None:
            raise NotFound("project_not_found", f"project {name} not found")
        self._repo.set_approval_mode(name, body.approval_mode)
        return self.approval_mode(name)

    def add(self, data: ProjectIn) -> Project:
        if self._repo.get_by_name(data.name) is not None:
            raise Conflict("project_exists", f"project {data.name} already exists")
        self._workspaces.mkdir(parents=True, exist_ok=True)
        path = self._workspaces / data.name
        try:
            result = self._executor.run(
                ["git", "clone", "--", data.git_url, str(path)], self._workspaces, self._timeout_s
            )
        except ExecutorError as e:
            raise self._fail_clone(path) from e
        if result.code != 0:
            raise self._fail_clone(path)
        self._exclude_work(path)
        try:
            branch = self._executor.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], path, self._timeout_s)
        except ExecutorError as e:
            raise self._fail_clone(path) from e
        if branch.code != 0 or not branch.stdout.strip():
            raise self._fail_clone(path)
        project = Project(
            id=str(uuid4()),
            name=data.name,
            git_url=data.git_url,
            host=data.host,
            status="ready",
            default_branch=branch.stdout.strip(),
            workspace=str(path),
            created_at=datetime.now(UTC).isoformat(),
        )
        self._repo.insert(project)
        return project

    def _exclude_work(self, path: Path) -> None:
        exclude = path / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        current = exclude.read_text() if exclude.is_file() else ""
        if "work/" in current.splitlines():
            return
        if current and not current.endswith("\n"):
            current += "\n"
        exclude.write_text(current + "work/\n")

    def _fail_clone(self, path: Path) -> ExternalError:
        shutil.rmtree(path, ignore_errors=True)
        return ExternalError("clone_failed", "could not clone the repository")
