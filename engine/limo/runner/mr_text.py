"""What a ticket's MR/PR says when it opens: the ticket, what it changes (the plan's Design, the build's
files) and how review works. The plan and reports stay local; only these excerpts reach the host."""

import json
import re
from pathlib import Path

from limo.requirements.paths import plan_rel, reports_dir

DESIGN_SHOWN = 2500  # characters of the plan's Design quoted in the description


def _section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if match is None:
        return ""
    body = re.sub(r"<!--.*?-->", "", match.group(1), flags=re.S)
    return body.strip()


def _latest_build_report(workspace: Path, ticket: str) -> str:
    reports = reports_dir(workspace)
    found = (
        sorted(reports.glob(f"{ticket}-build-r*.md"), key=lambda p: p.stat().st_mtime)
        if reports.is_dir()
        else []
    )
    return found[-1].read_text() if found else ""


def _facts(entry: dict[str, object]) -> str:
    parts = []
    for key, label in (
        ("requirement", "Requirement"),
        ("scenarios", "Scenarios"),
        ("depends_on", "Depends on"),
    ):
        value = entry.get(key)
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        if value:
            parts.append(f"{label}: {value}")
    return " · ".join(parts)


def mr_description(workspace: Path, ticket: str, title: str, board_json: str) -> str:
    """The MR/PR description for a ticket: its facts, the plan's Design, the files the build changed, and how
    review works (comments go to Limo's Build agent; approve and merge when done)."""
    entries = [e for e in json.loads(board_json or "[]") if isinstance(e, dict) and e.get("id") == ticket]
    lines = [f"**{ticket}: {title}**" if title else f"**{ticket}**"]
    facts = _facts(entries[0]) if entries else ""
    if facts:
        lines.append(facts)
    plan = workspace / plan_rel(ticket)
    design = _section(plan.read_text(), "Design") if plan.is_file() else ""
    if design:
        cut = design if len(design) <= DESIGN_SHOWN else design[:DESIGN_SHOWN].rstrip() + "\n…"
        lines += ["", "## Design", cut]
    files = _section(_latest_build_report(workspace, ticket), "Files changed")
    if files:
        lines += ["", "## Files changed", files]
    lines += [
        "",
        "## Review",
        "Please review and approve. Each comment goes to Limo's Build agent, which fixes it on this branch,"
        " answers here and asks you to review again. Approve and merge when it is ready; the ticket is done"
        " once this merges.",
    ]
    return "\n".join(lines)
