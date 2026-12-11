"""What a human needs when Limo escalates a ticket without a resolver run: the ticket's latest stage report,
cut down to its result and what went wrong."""

import re
from dataclasses import dataclass
from pathlib import Path

from limo.requirements.paths import reports_dir

_SECTIONS = ("Failures & findings", "Stop reason", "Routing")
_MAX_LINES = 4
_FIELD = re.compile(r"^(result|route|last_passed):\s*(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class ReportDigest:
    path: str
    text: str


def _section(text: str, name: str) -> list[str]:
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if match is None:
        return []
    lines = [line.strip() for line in match.group(1).splitlines() if line.strip()]
    headings = [line.removeprefix("### ") for line in lines if line.startswith("### ")]
    return headings or [line for line in lines if not line.startswith("```")][:_MAX_LINES]


def latest_report(workspace: Path, ticket: str) -> ReportDigest | None:
    """The newest plan/build/verify/close report of the ticket (resolver reports excluded), digested."""
    folder = reports_dir(workspace)
    if not folder.is_dir():
        return None
    rounds = set(review_rounds(workspace, ticket))
    reports = [
        p
        for p in folder.glob(f"{ticket}-*.md")
        if "-resolve-" not in p.name and str(p.relative_to(workspace)) not in rounds
    ]
    if not reports:
        return None
    path = max(reports, key=lambda p: p.stat().st_mtime)
    text = path.read_text()
    parts = [", ".join(f"{key}: {value.strip()}" for key, value in _FIELD.findall(text))]
    for name in _SECTIONS:
        lines = _section(text, name)
        if lines:
            parts.append(f"{name}: " + "; ".join(lines))
    rel = str(path.relative_to(workspace))
    return ReportDigest(rel, " · ".join(part for part in parts if part))


def review_rounds(workspace: Path, ticket: str) -> list[str]:
    """The ticket's MR review comment files (`TKT-n-review-<k>.md`, oldest first), workspace-relative."""
    folder = reports_dir(workspace)
    found = [
        (int(m.group(1)), p) for p in folder.glob(f"{ticket}-review-*.md") if (m := _ROUND.search(p.name))
    ]
    return [str(p.relative_to(workspace)) for _, p in sorted(found)]


_ROUND = re.compile(r"-review-(\d+)\.md$")


_ASKS = {
    "blocked": "Retry build with a fix, replan, or abandon {t}?",
    "limits": "{t} used its build tries. Retry build, replan, or abandon?",
    "no-transition": "{t}'s last run ended without moving it on. Retry that stage, replan, or abandon?",
    "crash": "{t}'s last run crashed. Retry it, or abandon {t}?",
    "timeout": "{t}'s last run timed out. Retry it, or abandon {t}?",
    "question": "{t} waits on an open question. What is the answer?",
    "review-rounds": "{t}: the reviewer keeps asking for changes. Read its last comment, then decide.",
}


def send_back_escalation(workspace: Path, ticket: str) -> tuple[str, str]:
    """(summary, ask) when verify sent a ticket back to Plan: Limo never re-plans on its own."""
    summary = f"Verify sent {ticket} back to Plan. Limo did not re-plan it on its own."
    digest = latest_report(workspace, ticket)
    if digest is not None:
        summary += f" Verify report {digest.path}: {digest.text}"
    return summary, f"Re-plan {ticket}, retry its build, or accept it as is?"


def forced_escalation(
    workspace: Path, ticket: str, trigger: str, status: str, attempts: int
) -> tuple[str, str]:
    """(summary, ask) for an incident sent to a human because the resolver limit is reached."""
    summary = (
        f"{ticket} is {status} (trigger: {trigger}). The resolver already tried {attempts} times since "
        "the last plan revision or human reply, so Limo did not run it again."
    )
    digest = latest_report(workspace, ticket)
    if digest is not None:
        summary += f" Latest report {digest.path}: {digest.text}"
    ask = _ASKS.get(trigger, "What should Limo do with {t}?").format(t=ticket)
    return summary, ask
