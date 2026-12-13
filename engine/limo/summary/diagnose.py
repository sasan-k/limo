"""Diagnose: a troubleshooter agent run on one ticket that finds why it keeps looping (build, resolver, fix
pass …) or is stuck, from everything Limo recorded, the code host's view, the branch, the database and
Limo's own source, and writes the cause and the fix (in the project or in Limo) to
`work/troubleshoot/TKT-n/diagnosis.md`. Runs only when a human presses Diagnose."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from limo.agents.models import Run, RunIn
from limo.agents.service import RunService
from limo.agents.troubleshoot_context import (
    DIAGNOSIS,
    HOST,
    RECORDS,
    prepare_view,
    troubleshoot_args,
    troubleshoot_rel,
    view_path,
)
from limo.common.errors import Conflict, NotFound
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.summary.troubleshoot import TroubleshootReport
from limo.vcs.worktrees import ticket_workspace

AGENT: Final = "troubleshooter"
ACTIVE = ("queued", "running")


class Diagnosis(BaseModel):
    """The latest Diagnose run of the ticket and what it wrote (None until it wrote it)."""

    run: Run | None
    text: str | None


@dataclass(frozen=True)
class DiagnosePaths:
    views: Path
    tickets: Path
    limo: Path  # Limo's own source (the factory repo)
    transcripts: Path


class TroubleshootAgent:
    def __init__(
        self,
        projects: ProjectRepo,
        runs: RunService,
        report: TroubleshootReport,
        host_snapshot: Callable[[Project, str], list[str]],
        paths: DiagnosePaths,
    ) -> None:
        self._projects = projects
        self._runs = runs
        self._report = report
        self._host = host_snapshot
        self._paths = paths

    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _found(self, project: Project, ticket: str) -> list[Run]:
        return self._runs.runs_with_args(project.id, AGENT, troubleshoot_args(ticket))

    def start(self, project_name: str, ticket: str) -> Run:
        """Write the records and the host's view, build the view of links, start the troubleshooter."""
        project = self._project(project_name)
        if any(r.status in ACTIVE for r in self._found(project, ticket)):
            raise Conflict("diagnose_running", f"{ticket} is being diagnosed already")
        records = self._report.report(project_name, ticket)  # NotFound for an unknown ticket
        folder = Path(project.workspace) / troubleshoot_rel(ticket)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / RECORDS).write_text(records)
        host = "\n".join(["# The MR as the code host shows it now", "", *self._host(project, ticket)])
        (folder / HOST).write_text(host + "\n")
        (folder / DIAGNOSIS).unlink(missing_ok=True)
        p = self._paths
        prepare_view(
            view_path(p.views, project.name, ticket),
            {
                "work": Path(project.workspace) / "work",
                "project": Path(project.workspace),
                "ticket": ticket_workspace(p.tickets, project.name, ticket),
                "limo": p.limo,
                "transcripts": p.transcripts,
            },
        )
        return self._runs.start(project_name, RunIn(agent=AGENT, args=troubleshoot_args(ticket)))

    def diagnosis(self, project_name: str, ticket: str) -> Diagnosis:
        project = self._project(project_name)
        found = self._found(project, ticket)
        path = Path(project.workspace) / troubleshoot_rel(ticket) / DIAGNOSIS
        return Diagnosis(run=found[0] if found else None, text=path.read_text() if path.is_file() else None)
