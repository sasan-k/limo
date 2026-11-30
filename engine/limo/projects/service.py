from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from limo.common.errors import Conflict, NotFound
from limo.projects.cloning import Cloner
from limo.projects.models import ApprovalModeBody, Project, ProjectIn
from limo.projects.repo import ProjectRepo


class ProjectService:
    def __init__(self, repo: ProjectRepo, cloner: Cloner, workspaces: Path) -> None:
        self._repo = repo
        self._cloner = cloner
        self._workspaces = workspaces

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
        path = self._workspaces / data.name
        branch = self._cloner.clone(data.git_url, path)
        self._exclude_work(path)
        project = Project(
            id=str(uuid4()),
            name=data.name,
            git_url=data.git_url,
            host=data.host,
            status="ready",
            default_branch=branch,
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
