"""What a guide run starts with: once every ticket of a requirement is done, it writes `check.md`, a short
plain-language checklist for testing the change in production, from the requirement and what Build did."""

import re
from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.spec_context import rq_rel
from limo.agents.tools import AccessScope
from limo.requirements.paths import WORK, reports_dir

GUIDE_FILE = "check.md"
REPORT_CHARS = 6000  # of each ticket's latest build report put in the prompt
TICKET_LINE = re.compile(r"^\s*-\s*id:\s*(TKT-\d+)\s*$", re.M)


def guide_scope(requirement: str) -> AccessScope:
    folder = f"{rq_rel(requirement)}/"
    return AccessScope(
        read=("context/", folder, f"{WORK}/reports/", f"{WORK}/plans/"),
        write=(f"{folder}{GUIDE_FILE}",),
        commands=(),
    )


def requirement_tickets(workspace: Path, requirement: str) -> list[str]:
    """The tickets its map.yaml lists, in order."""
    path = workspace / rq_rel(requirement) / "map.yaml"
    return TICKET_LINE.findall(path.read_text()) if path.is_file() else []


def _latest_build_report(workspace: Path, ticket: str) -> Preload | None:
    reports = reports_dir(workspace)
    if not reports.is_dir():
        return None
    found = sorted(reports.glob(f"{ticket}-build-*.md"), key=lambda p: p.stat().st_mtime)
    if not found:
        return None
    text = found[-1].read_text(errors="ignore")
    cut = text if len(text) <= REPORT_CHARS else text[:REPORT_CHARS].rstrip() + "\n…"
    return Preload(found[-1].relative_to(workspace).as_posix(), cut)


def guide_preloads(workspace: Path, requirement: str) -> list[Preload]:
    """The request, Spec's summary, REQs, scenarios and ticket map, context/INDEX.md, and each ticket's
    latest build report (what was actually built, files changed)."""
    folder = rq_rel(requirement)
    rels = [f"{folder}/request.md", f"{folder}/summary.md", f"{folder}/reqs.md", f"{folder}/map.yaml"]
    scenarios = sorted((workspace / folder / "scenarios").glob("*.feature"))
    rels += [p.relative_to(workspace).as_posix() for p in scenarios]
    rels.append("context/INDEX.md")
    preloads = read_preloads(workspace, rels)
    for ticket in requirement_tickets(workspace, requirement):
        report = _latest_build_report(workspace, ticket)
        if report is not None:
            preloads.append(report)
    return preloads


def guide_task(requirement: str, preloads: list[Preload]) -> str:
    return preload_task(f"requirement={requirement}\nwrite: {rq_rel(requirement)}/{GUIDE_FILE}", preloads)
