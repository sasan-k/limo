import re
from pathlib import Path

from limo.common.errors import NotFound
from limo.projects.models import Project, Repo
from limo.projects.repo import RepoRepo
from limo.requirements.paths import plan_rel

REPO_LINE = re.compile(r"^repo:\s*([a-z0-9][a-z0-9-]*)", re.M)


class ProjectRepos:
    """A project's repos (its own clone first) and the repo each ticket works on: the `repo:` line of its
    plan, else the first repo."""

    def __init__(self, repos: RepoRepo) -> None:
        self._repos = repos

    def all(self, project: Project) -> list[Repo]:
        return [project.repo(), *self._repos.list(project.id)]

    def multi(self, project: Project) -> bool:
        return bool(self._repos.list(project.id))

    def get(self, project: Project, name: str) -> Repo:
        found = next((r for r in self.all(project) if r.name == name), None)
        if found is None:
            raise NotFound("repo_not_found", f"project {project.name} has no repo {name}")
        return found

    def for_ticket(self, project: Project, ticket: str) -> Repo:
        name = planned_repo(Path(project.workspace), ticket)
        if name is None:
            return project.repo()
        return next((r for r in self.all(project) if r.name == name), project.repo())


def planned_repo(workspace: Path, ticket: str) -> str | None:
    """The repo a ticket's plan names (`repo: <name>`), or None without a plan or that line."""
    plan = workspace / plan_rel(ticket)
    found = REPO_LINE.search(plan.read_text(errors="ignore")) if plan.is_file() else None
    return None if found is None else found.group(1)
