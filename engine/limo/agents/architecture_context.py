"""What an architecture run starts with: the snapshot already in context/, and what it may touch."""

from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.tools import AccessScope

CONTEXT = "context/"
ADRS = "context/adr/"
# Reads the whole codebase and runs its build and tests; writes only the snapshot.
ARCHITECTURE_SCOPE = AccessScope(read=None, write=(CONTEXT,), commands=None)


def architecture_preloads(workspace: Path) -> list[Preload]:
    """Every snapshot file already in context/ (INDEX.md first); never the ADR records."""
    root = workspace / CONTEXT
    if not root.is_dir():
        return []
    rels = sorted(p.relative_to(workspace).as_posix() for p in root.rglob("*.md"))
    rels = [r for r in rels if not r.startswith(ADRS)]
    rels.sort(key=lambda r: r != "context/INDEX.md")
    return read_preloads(workspace, rels)


def architecture_task(mode: str, stack: str | None, preloads: list[Preload]) -> str:
    header = f"mode={mode}"
    if stack:
        header += f"\nchosen stack: {stack}"
    return preload_task(header, preloads)


def run_mode(args: str | None) -> str:
    """An architecture run's mode: the first word of its args (`init-existing repo=web` → init-existing)."""
    words = (args or "").split()
    return words[0] if words else "refresh"


def run_repo(args: str | None) -> str | None:
    """The repo an architecture run works on (`repo=<name>` in its args); None: the project's first repo."""
    return next((w.removeprefix("repo=") for w in (args or "").split() if w.startswith("repo=")), None)
