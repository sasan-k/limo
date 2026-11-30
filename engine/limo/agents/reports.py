from datetime import datetime
from pathlib import Path

from limo.agents.models import Run
from limo.agents.repo import RunRepo
from limo.common.errors import NotFound
from limo.projects.repo import ProjectRepo
from limo.requirements.paths import WORK
from limo.vcs.worktrees import stage_workspace

MAX_REPORT_BYTES = 256 * 1024
REPORT_GLOBS: dict[str, str] = {
    "plan": "plans/{ticket}.md",
    "build": "reports/{ticket}-build-*.md",
    "verify": "reports/{ticket}-verify-*.md",
    "close": "reports/{ticket}-close*.md",
}


class RunReports:
    """Reads the report a plan/build/verify/close run wrote: newest match written since the run started."""

    def __init__(self, runs: RunRepo, projects: ProjectRepo, tickets_root: Path | None) -> None:
        self._runs = runs
        self._projects = projects
        self._tickets_root = tickets_root

    def read(self, run_id: str) -> str:
        run = self._runs.get(run_id)
        if run is None:
            raise NotFound("run_not_found", f"run {run_id} not found")
        path = self._find(run)
        if path is None:
            raise NotFound("report_not_found", f"run {run_id} has no report")
        with path.open("rb") as f:
            return f.read(MAX_REPORT_BYTES).decode("utf-8", errors="replace")

    def _find(self, run: Run) -> Path | None:
        pattern = REPORT_GLOBS.get(run.agent)
        project = self._projects.get_by_name(run.project)
        if pattern is None or run.ticket is None or project is None:
            return None
        workspace = stage_workspace(self._tickets_root, project, run.agent, run.ticket)
        root = (workspace / WORK).resolve()
        since = datetime.fromisoformat(run.created_at).timestamp()
        found = [
            p
            for p in root.glob(pattern.format(ticket=run.ticket))
            if p.is_file() and p.resolve().is_relative_to(root) and p.stat().st_mtime >= since
        ]
        return max(found, key=lambda p: p.stat().st_mtime, default=None)
