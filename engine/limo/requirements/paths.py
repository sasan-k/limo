"""Where a project's work files live (no features: one work/ dir per project)."""

from pathlib import Path

WORK = "work"


def requirements_dir(workspace: Path) -> Path:
    return workspace / WORK / "requirements"


def rq_dir(workspace: Path, requirement: str) -> Path:
    return requirements_dir(workspace) / requirement


def reports_dir(workspace: Path) -> Path:
    return workspace / WORK / "reports"


def incidents_dir(workspace: Path) -> Path:
    return workspace / WORK / "incidents"


def plan_rel(ticket: str) -> str:
    return f"{WORK}/plans/{ticket}.md"
