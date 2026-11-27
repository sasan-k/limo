"""What a spec run starts with: the files put straight into its prompt, and what it may touch."""

from dataclasses import dataclass
from pathlib import Path

from limo.agents.tools import AccessScope
from limo.requirements.paths import WORK

ALWAYS = ("context/INDEX.md", "context/glossary.md")
SPEC_OUTPUTS = ("questions.md", "reqs.md", "nfr.md", "map.yaml")


@dataclass(frozen=True)
class Preload:
    path: str
    text: str


def rq_rel(requirement: str) -> str:
    return f"{WORK}/requirements/{requirement}"


def spec_scope(requirement: str) -> AccessScope:
    folder = f"{rq_rel(requirement)}/"
    return AccessScope(read=("context/", folder), write=(folder, "context/glossary.md"), commands=("fx",))


def spec_preloads(workspace: Path, requirement: str) -> list[Preload]:
    """request.md, context/INDEX.md and the glossary; on a resume also what spec already wrote."""
    folder = rq_rel(requirement)
    rels = [f"{folder}/request.md", *ALWAYS]
    rels += [f"{folder}/{name}" for name in SPEC_OUTPUTS]
    scenarios = sorted((workspace / folder / "scenarios").glob("*.feature"))
    rels += [p.relative_to(workspace).as_posix() for p in scenarios]
    return [Preload(rel, (workspace / rel).read_text()) for rel in rels if (workspace / rel).is_file()]


def spec_task(requirement: str, preloads: list[Preload]) -> str:
    parts = [
        f"requirement={requirement}",
        "These files are already loaded below; do not read them again.",
    ]
    for preload in preloads:
        parts.append(f'<file path="{preload.path}">\n{preload.text.rstrip()}\n</file>')
    return "\n\n".join(parts)
