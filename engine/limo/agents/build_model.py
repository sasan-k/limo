"""The model a ticket's build runs with: a human's pick on the ticket, else the plan's pick (its
`complexity:` line mapped through `build_models`), else the build agent's model."""

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from limo.agents.settings_repo import AgentSettingsRepo
from limo.projects.models import Project
from limo.requirements.paths import plan_rel
from limo.store.db import connect

Complexity = Literal["low", "medium", "high"]
COMPLEXITY_LINE = re.compile(r"^complexity:\s*(low|medium|high)\b", re.M)


class BuildModel(BaseModel):
    model: str
    source: Literal["user", "plan", "agent"]  # who picked it: a human on the ticket, the plan, Settings
    complexity: Complexity | None = None  # the plan's estimate; None without a plan or that line
    plan_model: str | None = None  # the plan's pick, what a reset returns to


def plan_complexity(workspace: Path, ticket: str) -> Complexity | None:
    """The plan's `complexity:` front-matter line, or None without a plan or that line."""
    plan = workspace / plan_rel(ticket)
    if not plan.is_file():
        return None
    head = re.match(r"---\n(.*?)\n---", plan.read_text(errors="ignore"), re.S)
    found = COMPLEXITY_LINE.search(head.group(1)) if head else None
    return None if found is None else found.group(1)  # type: ignore[return-value]


class TicketModelRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, ticket: str) -> str | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT model FROM ticket_build_model WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else row["model"]

    def set(self, project_id: str, ticket: str, model: str | None) -> None:
        conn = connect(self._db_path)
        try:
            if model is None:
                conn.execute(
                    "DELETE FROM ticket_build_model WHERE project_id = ? AND ticket = ?", (project_id, ticket)
                )
            else:
                conn.execute(
                    "INSERT INTO ticket_build_model (project_id, ticket, model, updated_at)"
                    " VALUES (?, ?, ?, ?)"
                    " ON CONFLICT(project_id, ticket) DO UPDATE SET model = excluded.model,"
                    " updated_at = excluded.updated_at",
                    (project_id, ticket, model, datetime.now(UTC).isoformat()),
                )
            conn.commit()
        finally:
            conn.close()


class BuildModels:
    def __init__(
        self, repo: TicketModelRepo, agents: AgentSettingsRepo, tiers: dict[str, str], default: str
    ) -> None:
        self._repo = repo
        self._agents = agents
        self._tiers = tiers
        self._default = default  # the build agent's configured model

    def resolve(self, project: Project, ticket: str) -> BuildModel:
        complexity = plan_complexity(Path(project.workspace), ticket)
        plan_model = self._tiers.get(complexity) if complexity else None
        picked = self._repo.get(project.id, ticket)
        if picked is not None:
            return BuildModel(model=picked, source="user", complexity=complexity, plan_model=plan_model)
        if plan_model is not None:
            return BuildModel(model=plan_model, source="plan", complexity=complexity, plan_model=plan_model)
        agent = self._agents.get("build") or self._default
        return BuildModel(model=agent, source="agent", complexity=complexity)

    def set(self, project: Project, ticket: str, model: str | None) -> BuildModel:
        """A human's pick for the ticket's next build runs; None returns to the plan's pick."""
        self._repo.set(project.id, ticket, model)
        return self.resolve(project, ticket)
