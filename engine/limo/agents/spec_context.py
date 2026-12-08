"""What a spec run starts with: the files put straight into its prompt, and what it may touch."""

from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.tools import AccessScope
from limo.requirements.paths import WORK

ALWAYS = ("context/INDEX.md", "context/glossary.md")
SPEC_OUTPUTS = ("summary.md", "questions.md", "reqs.md", "nfr.md", "map.yaml", "feedback.md")


def rq_rel(requirement: str) -> str:
    return f"{WORK}/requirements/{requirement}"


def spec_scope(requirement: str) -> AccessScope:
    folder = f"{rq_rel(requirement)}/"
    return AccessScope(read=("context/", folder), write=(folder, "context/glossary.md"), commands=("fx",))


def spec_preloads(workspace: Path, requirement: str) -> list[Preload]:
    """request.md, context/INDEX.md and the glossary; on a resume or a revision also what spec already wrote
    (ticket briefs included) and the human's feedback on the tickets."""
    folder = rq_rel(requirement)
    rels = [f"{folder}/request.md", *ALWAYS]
    rels += [f"{folder}/{name}" for name in SPEC_OUTPUTS]
    scenarios = sorted((workspace / folder / "scenarios").glob("*.feature"))
    briefs = sorted((workspace / folder / "tickets").glob("TKT-*.md"))
    rels += [p.relative_to(workspace).as_posix() for p in [*scenarios, *briefs]]
    return read_preloads(workspace, rels)


def spec_task(requirement: str, preloads: list[Preload]) -> str:
    return preload_task(f"requirement={requirement}", preloads)
