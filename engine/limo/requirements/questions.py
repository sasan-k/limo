"""Open questions in a requirement document's questions.md (`## Q-n [open] <text>` blocks)."""

import re
from dataclasses import dataclass
from pathlib import Path

from limo.requirements.paths import requirements_dir

HEAD = re.compile(r"^## (Q-\d+) \[(open|answered)\]\s*(.*)$")
TICKET_ID = re.compile(r"TKT-\d+")


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    detail: str


def _blocks(lines: list[str]) -> list[tuple[int, int, re.Match[str]]]:
    """(start, end, head match) per question block."""
    heads = [(i, m) for i, line in enumerate(lines) if (m := HEAD.match(line.rstrip("\n")))]
    ends = [i for i, _ in heads[1:]] + ([len(lines)] if heads else [])
    return [(start, end, m) for (start, m), end in zip(heads, ends, strict=True)]


def open_questions(path: Path) -> list[Question]:
    if not path.is_file():
        return []
    lines = path.read_text().splitlines()
    result = []
    for start, end, m in _blocks(lines):
        if m.group(2) != "open":
            continue
        detail = "\n".join(line for line in lines[start + 1 : end] if line.startswith("- options:"))
        result.append(Question(m.group(1), m.group(3).strip(), detail.removeprefix("- options:").strip()))
    return result


def answer(path: Path, question: str, text: str, source: str) -> bool:
    """Mark `question` answered with `text`; False when it is not an open question in this file."""
    if not path.is_file():
        return False
    lines = path.read_text().splitlines(keepends=True)
    block = next((b for b in _blocks(lines) if b[2].group(1) == question and b[2].group(2) == "open"), None)
    if block is None:
        return False
    head, end, _ = block
    lines[head] = lines[head].replace(f"## {question} [open]", f"## {question} [answered]", 1)
    entry = f"- answer: {text} (source: {source})\n"
    found = next((j for j in range(head + 1, end) if lines[j].startswith("- answer:")), None)
    if found is not None:
        lines[found] = entry
    else:
        last = max(j for j in range(head, end) if lines[j].strip())
        if not lines[last].endswith("\n"):
            lines[last] += "\n"
        lines.insert(last + 1, entry)
    path.write_text("".join(lines))
    return True


def question_files(workspace: Path) -> list[Path]:
    return sorted(requirements_dir(workspace).glob("RQ-*/questions.md"))


def answer_anywhere(workspace: Path, question: str, text: str, source: str) -> bool:
    """Question IDs are unique per project, so the open question is in at most one document."""
    return any(answer(path, question, text, source) for path in question_files(workspace))


def blocking_questions(workspace: Path) -> dict[str, str]:
    """Ticket → open question that blocks it (`- blocks:` lines naming TKT-n)."""
    result: dict[str, str] = {}
    for path in question_files(workspace):
        lines = path.read_text().splitlines()
        for start, end, m in _blocks(lines):
            if m.group(2) != "open":
                continue
            for line in lines[start + 1 : end]:
                if line.startswith("- blocks:"):
                    for ticket in TICKET_ID.findall(line):
                        result[ticket] = m.group(1)
    return result
