"""What a plan run starts with: the files every plan reads first, put straight into its prompt, so it spends
no turns on them (each later turn re-sends what earlier turns read)."""

import re
from pathlib import Path

from limo.agents.preload import Preload, read_preloads
from limo.requirements.paths import requirements_dir

ALWAYS = (
    "context/INDEX.md",
    "context/code-rules.md",
    "context/security.md",
    "context/performance.md",
    "context/testing.md",
    "context/layout.md",
)
RQ_FILES = ("map.yaml", "nfr.md", "questions.md")
TEMPLATE = "templates/plan.md"


def ticket_requirement(workspace: Path, ticket: str) -> str | None:
    """The RQ-n whose map.yaml lists `ticket`."""
    entry = re.compile(rf"^\s*- id:\s*{re.escape(ticket)}\s*$", re.M)
    for path in sorted(requirements_dir(workspace).glob("*/map.yaml")):
        if entry.search(path.read_text(errors="ignore")):
            return path.parent.name
    return None


def _requirement_rels(workspace: Path, requirement: str | None) -> list[str]:
    """A requirement document's map.yaml, nfr.md, questions.md and scenarios."""
    if requirement is None:
        return []
    folder = requirements_dir(workspace) / requirement
    rels = [(folder / name).relative_to(workspace).as_posix() for name in RQ_FILES]
    return rels + [
        p.relative_to(workspace).as_posix() for p in sorted((folder / "scenarios").glob("*.feature"))
    ]


def _with_template(workspace: Path, rels: list[str], skill_dir: Path) -> list[Preload]:
    """Those files, then the plan template."""
    preloads = read_preloads(workspace, rels)
    template = skill_dir / TEMPLATE
    if template.is_file():
        preloads.append(Preload(f"{TEMPLATE} (read_ref)", template.read_text()))
    return preloads


def plan_preloads(
    workspace: Path, skill_dir: Path, ticket: str, repos: list[str] | None = None
) -> list[Preload]:
    """The always-read context docs, the ticket's requirement files and scenarios, and the plan template.
    In a multi-repo plan view (`repos`), each repo's `context/INDEX.md` instead of the always-read docs:
    which other docs to read depends on the repo the plan picks."""
    rels = list(ALWAYS) if repos is None else [f"{name}/context/INDEX.md" for name in repos]
    requirement = ticket_requirement(workspace, ticket)
    return _with_template(workspace, rels + _requirement_rels(workspace, requirement), skill_dir)


def view_task(task: str, repos: list[str]) -> str:
    """The task of a multi-repo plan: which repos it chooses from (see "Several repos" in the prompt)."""
    names = ", ".join(repos)
    return f"{task}\nrepos: {names} (multi-repo plan view: one folder per repo; write only under work/)"


BATCH = "batch"  # a plan run's args when it plans the Board's planning column in one session


def batch_preloads(workspace: Path, skill_dir: Path, tickets: list[str], repos: list[str]) -> list[Preload]:
    """One batch plan's prompt: every repo's always-read docs (once for all tickets), each requirement
    document the tickets come from (map.yaml, nfr.md, questions.md, scenarios; once per document) and the
    plan template."""
    rels = [f"{name}/{rel}" for name in repos for rel in ALWAYS]
    for requirement in dict.fromkeys(ticket_requirement(workspace, t) for t in tickets):
        rels += _requirement_rels(workspace, requirement)
    return _with_template(workspace, rels, skill_dir)


def batch_task(tickets: list[str], repos: list[str]) -> str:
    return (
        f"mode=batch tickets={' '.join(tickets)}\nrepos: {', '.join(repos)}"
        " (plan view: one folder per repo on its default branch; write only under work/)"
    )
