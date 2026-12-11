"""What a review fix pass starts with, so it does not spend turns finding it: the plan's Design, the last
build report's files and changes outside the plan, every earlier review round with the agent's answers (the
ledger)."""

import re
from pathlib import Path

from limo.agents.preload import Preload
from limo.requirements.paths import plan_rel, reports_dir

LEDGER_CHARS = 16_000  # newest rounds first kept whole; older ones dropped past this
_ROUND = re.compile(r"-review-(\d+)\.md$")


def _section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return "" if match is None else re.sub(r"<!--.*?-->", "", match.group(1), flags=re.S).strip()


def _rounds(folder: Path, ticket: str) -> list[int]:
    found = {int(m.group(1)) for p in folder.glob(f"{ticket}-review-*.md") if (m := _ROUND.search(p.name))}
    return sorted(found)


def ledger(workspace: Path, ticket: str) -> str:
    """Every review round, oldest first: the comments, then the agent's answers (none yet on the newest)."""
    folder = reports_dir(workspace)
    if not folder.is_dir():
        return ""
    parts: list[str] = []
    for k in _rounds(folder, ticket):
        comments = (folder / f"{ticket}-review-{k}.md").read_text().strip()
        answers = folder / f"{ticket}-build-review-{k}.md"
        said = (
            answers.read_text().strip() if answers.is_file() else "(not answered yet: this pass answers it)"
        )
        parts.append(f"### Round {k}\nComments:\n{comments}\n\nAnswers:\n{said}")
    kept: list[str] = []
    for part in reversed(parts):
        if kept and sum(len(p) for p in kept) + len(part) > LEDGER_CHARS:
            break
        kept.append(part)
    return "\n\n".join(reversed(kept))


def _latest_build_report(folder: Path, ticket: str) -> str:
    found = (
        sorted(folder.glob(f"{ticket}-build-r[0-9]*.md"), key=lambda p: p.stat().st_mtime)
        if folder.is_dir()
        else []
    )
    return found[-1].read_text() if found else ""


def review_preloads(workspace: Path, ticket: str) -> list[Preload]:
    """The review fix pass's context: only what exists."""
    preloads: list[Preload] = []
    plan = workspace / plan_rel(ticket)
    design = _section(plan.read_text(), "Design") if plan.is_file() else ""
    if design:
        preloads.append(Preload(f"{plan_rel(ticket)} (## Design only)", design))
    report = _latest_build_report(reports_dir(workspace), ticket)
    built = "\n\n".join(
        f"## {name}\n{body}" for name in ("Files changed", "Deviations") if (body := _section(report, name))
    )
    if built:
        preloads.append(Preload("latest build report (Files changed, Deviations)", built))
    rounds = ledger(workspace, ticket)
    if rounds:
        preloads.append(Preload("review ledger (every round: comments and your answers)", rounds))
    return preloads
