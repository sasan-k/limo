"""Audit (was Diagnose): a troubleshooter agent run on one ticket that finds why it took so many round
trips (build, resolver, fix pass …), cost so much or is stuck, from everything Limo recorded, the ticket's
token audit, the code host's view, the branch, the database and Limo's own source, and writes
`work/troubleshoot/TKT-n/diagnosis.md`: a plain part for a person and a precise part for an agent that
changes Limo. Runs only when a human presses Run audit (the ticket's Audit step, shown once an audit is
due, or Troubleshoot)."""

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
    TOKENS,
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
AUDIT_BUILDS = 3  # build runs (first build and fix passes) that make the Audit step due
AUDIT_RESOLVER = 3  # resolver runs that make it due


class Diagnosis(BaseModel):
    """The latest audit run of the ticket and what it wrote (None until it wrote it), and why an audit is
    due: too many builds or resolver runs, or the ticket's budget spent (empty: not due)."""

    run: Run | None
    text: str | None
    due: list[str] = []


@dataclass(frozen=True)
class AuditSources:
    host_snapshot: Callable[[Project, str], list[str]]  # the MR as the code host shows it now
    token_digest: Callable[[str, str], str]  # (project name, ticket) → the rules-based token audit
    budget_over: Callable[[str, str], str | None]  # (project id, ticket) → "budget spent: …" or None


def audit_due(runs: list[Run], budget_over: str | None) -> list[str]:
    """Why the ticket's round trips or spend call for an audit."""
    due: list[str] = []
    builds = sum(r.agent == "build" for r in runs)
    resolvers = sum(r.agent == "resolver" for r in runs)
    if builds >= AUDIT_BUILDS:
        due.append(f"{builds} builds")
    if resolvers >= AUDIT_RESOLVER:
        due.append(f"{resolvers} resolver runs")
    if budget_over:
        due.append(budget_over)
    return due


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
        paths: DiagnosePaths,
        audit: AuditSources,
    ) -> None:
        self._projects = projects
        self._runs = runs
        self._report = report
        self._paths = paths
        self._audit = audit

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
        host = "\n".join(
            ["# The MR as the code host shows it now", "", *self._audit.host_snapshot(project, ticket)]
        )
        (folder / HOST).write_text(host + "\n")
        (folder / TOKENS).write_text(self._audit.token_digest(project_name, ticket))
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
        due = audit_due(
            self._runs.runs_for_ticket(project.id, ticket), self._audit.budget_over(project.id, ticket)
        )
        return Diagnosis(
            run=found[0] if found else None, text=path.read_text() if path.is_file() else None, due=due
        )
