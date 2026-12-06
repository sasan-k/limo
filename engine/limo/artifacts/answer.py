"""A review feedback run's final answer, split: the reply for the MR, the MR settings it asks the engine to
set (`## MR changes`), and what only the human can do (`## Needs you`), which never goes to the reviewer."""

import re
from dataclasses import dataclass

from limo.hosts.ports import MrChanges

HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$")
MR_CHANGES = "mr changes"
NEEDS_YOU = "needs you"


@dataclass(frozen=True)
class RunAnswer:
    reply: str
    changes: MrChanges | None
    needs_you: list[str]


def _sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """The lines outside the two sections, and each section's lines."""
    rest: list[str] = []
    found: dict[str, list[str]] = {}
    current: list[str] = rest
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading:
            name = heading.group(1).strip().lower().rstrip(":")
            current = found.setdefault(name, []) if name in (MR_CHANGES, NEEDS_YOU) else rest
            if current is rest:
                rest.append(line)
            continue
        current.append(line)
    return rest, found


def _changes(lines: list[str]) -> MrChanges | None:
    """`labels: a, b`, `assignee: login|me`, `description:` (the rest of the section is the description)."""
    labels: tuple[str, ...] = ()
    assignee: str | None = None
    description: str | None = None
    for i, line in enumerate(lines):
        key, _, value = line.strip().removeprefix("- ").partition(":")
        key = key.strip().lower()
        if key == "description":
            description = "\n".join([value.strip(), *lines[i + 1 :]]).strip() or None
            break
        if key == "labels":
            labels = tuple(label.strip().strip("`") for label in value.split(",") if label.strip())
        elif key == "assignee" and value.strip():
            assignee = value.strip().strip("`")
    if description is None and not labels and assignee is None:
        return None
    return MrChanges(description=description, labels=labels, assignee=assignee)


def _items(lines: list[str]) -> list[str]:
    """One item per `- ` bullet (its wrapped lines joined)."""
    items: list[str] = []
    for line in lines:
        text = line.strip()
        if text.startswith(("- ", "* ")):
            items.append(text[2:].strip())
        elif text and items:
            items[-1] += f" {text}"
        elif text:
            items.append(text)
    return [item for item in items if item and item.lower() not in ("none", "nothing")]


def parse_answer(text: str) -> RunAnswer:
    rest, found = _sections(text)
    return RunAnswer(
        reply="\n".join(rest).strip(),
        changes=_changes(found.get(MR_CHANGES, [])),
        needs_you=_items(found.get(NEEDS_YOU, [])),
    )


def describe(changes: MrChanges) -> str:
    """The settings in words, for a to-do when the host refused them."""
    parts = [f"labels {', '.join(changes.labels)}"] if changes.labels else []
    parts += [f"assignee {changes.assignee}"] if changes.assignee else []
    parts += [f"description:\n{changes.description}"] if changes.description else []
    return "; ".join(parts)
