"""What an architecture run starts with: the snapshot already in context/, and what it may touch."""

from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.tools import AccessScope

CONTEXT = "context/"
ADRS = "context/adr/"
# Reads the whole codebase and runs its build and tests; writes only the snapshot.
ARCHITECTURE_SCOPE = AccessScope(read=None, write=(CONTEXT,), commands=None)
# Applying review feedback: the snapshot, its ADR records (this MR's own, so readable here) and the repo's
# agent guidance and other docs (CLAUDE.md, AGENTS.md, .claude/, any *.md); never code.
AGENT_DOCS = ("CLAUDE.md", "AGENTS.md", ".claude/")
REVISE_SCOPE = AccessScope(
    read=None, write=(CONTEXT, *AGENT_DOCS), commands=None, write_suffixes=(".md",), read_adrs=True
)


def architecture_scope(mode: str) -> AccessScope:
    return REVISE_SCOPE if mode == "revise" else ARCHITECTURE_SCOPE


def architecture_preloads(workspace: Path) -> list[Preload]:
    """Every snapshot file already in context/ (INDEX.md first); never the ADR records."""
    root = workspace / CONTEXT
    if not root.is_dir():
        return []
    rels = sorted(p.relative_to(workspace).as_posix() for p in root.rglob("*.md"))
    rels = [r for r in rels if not r.startswith(ADRS)]
    rels.sort(key=lambda r: r != "context/INDEX.md")
    return read_preloads(workspace, rels)


def architecture_task(mode: str, note: str | None, preloads: list[Preload]) -> str:
    """`note`: the chosen stack (init-new), or the review feedback to apply (revise)."""
    header = f"mode={mode}"
    if note and mode == "revise":
        header += f"\n{note}"
    elif note:
        header += f"\nchosen stack: {note}"
    return preload_task(header, preloads)


def run_mode(args: str | None) -> str:
    """An architecture run's mode: the first word of its args (`init-existing repo=web` → init-existing)."""
    words = (args or "").split()
    return words[0] if words else "refresh"


def run_upto(args: str | None) -> str | None:
    """The newest MR comment a revise run applies (`upto=<id>` in its args), if it took any."""
    return next((w.removeprefix("upto=") for w in (args or "").split() if w.startswith("upto=")), None)


def run_repo(args: str | None) -> str | None:
    """The repo an architecture run works on (`repo=<name>` in its args); None: the project's first repo."""
    return next((w.removeprefix("repo=") for w in (args or "").split() if w.startswith("repo=")), None)
