"""Files put straight into an agent's prompt, so it does not spend tool calls reading them."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Preload:
    path: str
    text: str


def read_preloads(workspace: Path, rels: list[str]) -> list[Preload]:
    """The files of `rels` that exist, in that order."""
    return [Preload(rel, (workspace / rel).read_text()) for rel in rels if (workspace / rel).is_file()]


def preload_task(header: str, preloads: list[Preload]) -> str:
    parts = [header]
    if preloads:
        parts.append("These files are already loaded below; do not read them again.")
    for preload in preloads:
        parts.append(f'<file path="{preload.path}">\n{preload.text.rstrip()}\n</file>')
    return "\n\n".join(parts)
