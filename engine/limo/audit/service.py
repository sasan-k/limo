"""Token audit of a ticket or requirement: the rules-based audit (GET), and the auditor agent's run that
reads it with the run transcripts and writes its findings and fixes to `work/audits/<scope>/report.md`."""

import re
from pathlib import Path

from pydantic import BaseModel

from limo.agents.models import Run, RunIn
from limo.agents.service import RunService
from limo.audit.analysis import analyse_file
from limo.audit.digest import REPORT_FILE, audit_rel, write_bundle
from limo.audit.recorder import ContextAudit
from limo.audit.tokens import TokenAudit, build_audit
from limo.common.errors import Conflict, NotFound, Unprocessable
from limo.cost.ports import RequirementIndex
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo

SCOPE = re.compile(r"^(TKT|RQ)-\d+$")
AUDITOR = "auditor"
ACTIVE = ("queued", "running")
HISTORY = 30  # latest runs of an agent that say what its run usually costs


class AuditAnalysis(BaseModel):
    """The auditor agent's latest run on this scope and its report (None until it wrote one)."""

    run: Run | None
    report: str | None


def scope_args(scope: str) -> str:
    return f"audit={scope.lower()}"


def args_scope(args: str | None) -> str | None:
    """`audit=tkt-12` → TKT-12."""
    raw = (args or "").removeprefix("audit=").upper()
    return raw if (args or "").startswith("audit=") and SCOPE.match(raw) else None


class TokenAuditService:
    def __init__(
        self,
        projects: ProjectRepo,
        runs: RunService,
        requirements: RequirementIndex,
        transcripts: ContextAudit,
        skills_dir: Path,
    ) -> None:
        self._projects = projects
        self._runs = runs
        self._requirements = requirements
        self._transcripts = transcripts
        self._skills_dir = skills_dir

    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    @staticmethod
    def _check(scope: str) -> None:
        if not SCOPE.match(scope):
            raise Unprocessable("invalid_scope", "audit a ticket (TKT-n) or a requirement (RQ-n)")

    def _scope_runs(self, project: Project, scope: str) -> tuple[list[Run], list[str]]:
        """Every run of the ticket (or of the requirement and its tickets), oldest first, and notes on
        runs shared with other tickets."""
        if scope.startswith("TKT-"):
            tickets = {scope}
            runs = self._runs.runs_for_ticket(project.id, scope)
        else:
            tickets = {t for t, rq in self._requirements.ticket_requirements(project).items() if rq == scope}
            runs = [self._runs.get(r.id) for r in self._runs.runs_for_requirement(project.id, scope)]
            for ticket in sorted(tickets):
                runs += self._runs.runs_for_ticket(project.id, ticket)
        notes: list[str] = []
        for batch in self._runs.runs_with_args(project.id, "plan", "batch"):
            planned = set((batch.note or "").split())
            if planned & tickets:
                runs.append(batch)
                if planned - tickets:
                    notes.append(
                        f"Plan run {batch.id[:8]} planned {len(planned)} tickets in one session; its whole"
                        f" cost is shown here, though it also served {', '.join(sorted(planned - tickets))}."
                    )
        unique = {r.id: r for r in runs if r.agent != AUDITOR}
        return sorted(unique.values(), key=lambda r: r.created_at), notes

    def audit(self, project_name: str, scope: str) -> TokenAudit:
        self._check(scope)
        project = self._project(project_name)
        runs, notes = self._scope_runs(project, scope)
        items = []
        for run in runs:
            path = self._transcripts.path(run.id)
            report = analyse_file(path, top=1000) if path.is_file() else None
            items.append((run, self._runs.tool_calls(run.id), report))
        history = {a: self._runs.runs_for_agent(project.id, a, HISTORY) for a in {r.agent for r in runs}}
        return build_audit(scope, items, notes, history)

    def start(self, project_name: str, scope: str) -> Run:
        """Analyze: write the audit's files and start the auditor on them (one at a time per scope)."""
        audit = self.audit(project_name, scope)
        if not audit.runs:
            raise NotFound("nothing_to_audit", f"{scope} has no agent runs yet")
        project = self._project(project_name)
        if any(r.status in ACTIVE for r in self._runs.runs_with_args(project.id, AUDITOR, scope_args(scope))):
            raise Conflict("audit_running", f"an audit of {scope} is already running")
        write_bundle(Path(project.workspace), audit, self._skills_dir)
        return self._runs.start(project_name, RunIn(agent="auditor", args=scope_args(scope)))

    def analysis(self, project_name: str, scope: str) -> AuditAnalysis:
        self._check(scope)
        project = self._project(project_name)
        found = self._runs.runs_with_args(project.id, AUDITOR, scope_args(scope))
        path = Path(project.workspace) / audit_rel(scope) / REPORT_FILE
        return AuditAnalysis(
            run=found[0] if found else None, report=path.read_text() if path.is_file() else None
        )
