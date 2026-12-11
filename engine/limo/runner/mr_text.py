"""What a ticket's MR/PR says: the ticket and the issue it closes, the problem (its spec), the solution (the
plan's Design), the build's files and how review works. Rewritten on every push. The plan and reports stay
local; only these excerpts reach the host."""

import json
import re
from pathlib import Path

from limo.requirements.paths import plan_rel, reports_dir
from limo.requirements.ticket_doc import ticket_meta, ticket_spec

SHOWN = 2500  # characters of the spec and of the plan's Design quoted in the description


def _section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if match is None:
        return ""
    body = re.sub(r"<!--.*?-->", "", match.group(1), flags=re.S)
    return body.strip()


def _cut(text: str) -> str:
    return text if len(text) <= SHOWN else text[:SHOWN].rstrip() + "\n…"


def _latest_build_report(workspace: Path, ticket: str) -> str:
    reports = reports_dir(workspace)
    found = (
        sorted(reports.glob(f"{ticket}-build-r[0-9]*.md"), key=lambda p: p.stat().st_mtime)
        if reports.is_dir()
        else []
    )
    return found[-1].read_text() if found else ""


def _demote(markdown: str) -> str:
    """Headings one level down, so the spec's own `## Requirements` sit under `## Problem`."""
    return re.sub(r"^(#+) ", r"#\1 ", markdown, flags=re.M)


CHANGE_TYPES = ("feat", "fix", "refactor", "perf", "test", "docs", "build", "ci", "chore", "style", "revert")
CHANGE_LINE = re.compile(r"^change:\s*([a-z]+)\s*(?:\(\s*([^()\n]+?)\s*\))?\s*(?:#.*)?$", re.M)


def _front_matter(text: str) -> str:
    match = re.match(r"---\n(.*?)\n---", text, re.S)
    return match.group(1) if match else ""


def mr_title(workspace: Path, ticket: str, title: str, repo: str) -> str:
    """`type(scope): title` (Conventional Commits) from the plan's `change: type(scope)` line; without that
    line (or with an unknown type) `feat` and the repo's name as the scope."""
    plan = workspace / plan_rel(ticket)
    found = CHANGE_LINE.search(_front_matter(plan.read_text(errors="ignore"))) if plan.is_file() else None
    kind = found.group(1) if found and found.group(1) in CHANGE_TYPES else "feat"
    scope = (found.group(2) if found else None) or repo
    return f"{kind}({scope}): {title or ticket}"


def mr_description(
    workspace: Path, ticket: str, board_json: str, issues: dict[str, int], closes: str = ""
) -> str:
    """The MR/PR description for a ticket: its title, `closes` (e.g. `Closes #12`), Problem (its spec:
    requirement, scope, dependencies, REQs, NFRs, decisions), Solution (the plan's Design), the files the
    build changed, its changes outside the plan, and how review works (comments go to the agent; approve and
    merge when done). `issues` maps ticket ids to issue numbers (dependency links)."""
    rows = [e for e in json.loads(board_json or "[]") if isinstance(e, dict) and e.get("id") == ticket]
    title = str(rows[0].get("title") or "") if rows else ""
    lines = [f"**{ticket}: {title}**" if title else f"**{ticket}**"]
    if closes:
        lines += ["", closes]
    problem = _demote(ticket_spec(workspace, ticket_meta(rows[0]), issues)) if rows else ""
    lines += ["", "## Problem", _cut(problem) if problem else title or ticket]
    plan = workspace / plan_rel(ticket)
    design = _section(plan.read_text(), "Design") if plan.is_file() else ""
    if design:
        lines += ["", "## Solution", _cut(design)]
    report = _latest_build_report(workspace, ticket)
    files = _section(report, "Files changed")
    if files:
        lines += ["", "## Files changed", files]
    outside = _section(report, "Deviations")
    if outside and outside.strip("-` \n").lower() != "none":  # flagged up front: the reviewer need not ask
        lines += ["", "## Changes outside the plan", _cut(outside)]
    checks = _section(report, "Pre-review gate")
    if (
        checks
    ):  # what the agent ran before asking: the reviewer and the person see what was and was not checked
        lines += ["", "## Checks run before review", _cut(checks)]
    lines += [
        "",
        "## Review",
        "Please review and approve. Each comment goes to the agent, which fixes it on this branch,"
        " answers here and asks you to review again once the pipeline is green. Approve and merge when it is"
        " ready; the ticket is done once this merges.",
    ]
    return "\n".join(lines)
