"""What QA (does the change work, shown) and Docs (the user guide) start with, and what each may write."""

import re
from pathlib import Path

from limo.agents.preload import Preload
from limo.agents.read_only import read_only_look
from limo.agents.review_context import review_preloads
from limo.agents.tools import AccessScope
from limo.requirements.paths import WORK, plan_rel, reports_dir, requirements_dir
from limo.requirements.ticket_doc import rq_blocks

QA_DIR = "QA_DIR"  # where scripts/qa keeps the evidence of the run's round
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".adoc")
# Markdown that is no user guide: Limo's own files, and instructions agents read
NOT_GUIDES = ("context/", f"{WORK}/", ".claude/", ".github/", "skills/", "CLAUDE.md", "AGENTS.md")
DOC_DIRS = ("docs/", "doc/", "documentation/")
SCENARIO = re.compile(r"\bSC-\d+(?:\.\d+)?\b")
_ROUND = re.compile(r"^round=(\d+)$")


def qa_round(args: str | None) -> int:
    found = _ROUND.match(args or "")
    return int(found.group(1)) if found else 1


def qa_rel(ticket: str, args: str | None) -> str:
    """The round's evidence folder, workspace-relative."""
    return f"{WORK}/qa/{ticket}/{qa_round(args)}"


def docs_report(workspace: Path, ticket: str) -> Path:
    return reports_dir(workspace) / f"{ticket}-docs.md"


def qa_scope(ticket: str, args: str | None) -> AccessScope:
    """Reads and runs anything; writes only its verdict and browser scripts, never the change or evidence."""
    folder = qa_rel(ticket, args)
    return AccessScope(
        read=None, write=(f"{folder}/result.json", f"{folder}/scripts/"), commands=None, hide_secrets=True
    )


def docs_scope(ticket: str) -> AccessScope:
    """Reads anything; writes documentation files but not `context/` (Build keeps it) nor other work files."""
    return AccessScope(
        read=None,
        write=(*DOC_DIRS, f"{WORK}/reports/{ticket}-docs.md"),
        write_suffixes=DOC_SUFFIXES,
        never_write=NOT_GUIDES,
        commands=("git",),
        command_rule=read_only_look,
        hide_secrets=True,
    )


def _scenarios(workspace: Path, ticket: str) -> str:
    """The scenarios the ticket's plan covers, as written by spec."""
    plan = workspace / plan_rel(ticket)
    ids = set(SCENARIO.findall(plan.read_text())) if plan.is_file() else set()
    folder = requirements_dir(workspace)
    if not ids or not folder.is_dir():
        return ""
    blocks = {k: v for rq in sorted(folder.glob("RQ-*")) for k, v in rq_blocks(workspace, rq.name).items()}
    return "\n\n".join(blocks[i].strip() for i in sorted(ids) if i in blocks)


def proof_preloads(workspace: Path, ticket: str) -> list[Preload]:
    """The ticket's brief and scenarios, then the plan's Design and Build's report (as for a fix pass)."""
    out: list[Preload] = []
    for brief in sorted(requirements_dir(workspace).glob(f"RQ-*/tickets/{ticket}.md"))[-1:]:
        out.append(Preload(f"the ticket's brief ({brief.parent.parent.name})", brief.read_text()))
    scenarios = _scenarios(workspace, ticket)
    if scenarios:
        out.append(Preload("the ticket's scenarios", scenarios))
    out += [p for p in review_preloads(workspace, ticket) if not p.path.startswith("review ledger")]
    index = workspace / "context" / "INDEX.md"
    if index.is_file():
        out.append(Preload("context/INDEX.md", index.read_text()))
    return out
