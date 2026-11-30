import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

SC_TAG = re.compile(r"@(SC-\d+)\b")
TICKET_ID = re.compile(r"TKT-\d+")


def _read_inside(path: Path, root: Path) -> str:
    """Text of `path` if it is a file resolving inside `root`, else ''."""
    resolved = path.resolve()
    if not resolved.is_file() or not resolved.is_relative_to(root.resolve()):
        return ""
    return resolved.read_text(errors="ignore")


def scenario_texts(feature_dir: Path) -> dict[str, str]:
    """Map each @SC-n tag in <feature_dir>/features/*.feature to the lines of its scenario block."""
    blocks: dict[str, list[str]] = {}
    for path in sorted((feature_dir / "features").glob("*.feature")):
        current: list[str] | None = None
        for line in _read_inside(path, feature_dir).splitlines():
            tag = SC_TAG.search(line) if line.lstrip().startswith("@") else None
            if tag:
                current = blocks.setdefault(tag.group(1), [])
            elif current is not None:
                current.append(line)
    return {sc: "\n".join(lines) for sc, lines in blocks.items()}


def ticket_haystack(feature_dir: Path, ticket: Mapping[str, Any], scenarios: Mapping[str, str]) -> str:
    """Casefolded title + scenario blocks + plan text of one `fx board` row."""
    ticket_id = str(ticket["id"])
    plan = ""
    if TICKET_ID.fullmatch(ticket_id):
        plan = _read_inside(feature_dir / "plans" / f"{ticket_id}.md", feature_dir)
    blocks = [scenarios.get(str(sc), "") for sc in ticket.get("scenarios", [])]
    return "\n".join([str(ticket["title"]), *blocks, plan]).casefold()
