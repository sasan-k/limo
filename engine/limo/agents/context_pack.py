import re

# `path`, `path:10-20`, `path`:10-20, and several ranges `path:10-20,30-40` (inside or after the backticks)
_ENTRY = re.compile(r"^- `([^`:]+)(?::([\d,\- ]+))?`(?::([\d,\- ]+))?")
_RANGE = re.compile(r"(\d+)-(\d+)")
_STEP_FILE = re.compile(r"^- file: `([^`:]+)`")


def _span(ranges: str | None) -> tuple[int, int] | None:
    """Several ranges read as one span, from the first start to the last end."""
    pairs = [(int(a), int(b)) for a, b in _RANGE.findall(ranges or "")]
    if not pairs:
        return None
    return min(a for a, _ in pairs), max(b for _, b in pairs)


def parse_context_pack(plan_text: str) -> dict[str, tuple[int, int] | None]:
    """Map each path in the plan's `## Context pack` section to its line range, or None for the whole file."""
    result: dict[str, tuple[int, int] | None] = {}
    in_section = False
    for line in plan_text.splitlines():
        if line == "## Context pack":
            in_section = True
            continue
        if in_section and line.startswith("## "):
            break
        if not in_section:
            continue
        match = _ENTRY.match(line)
        if match is None:
            continue
        path, inside, after = match.groups()
        result[path] = _span(inside or after)
    return result


def step_files(plan_text: str) -> set[str]:
    """Paths a step creates or edits (`- file:` lines): always readable whole, whatever the pack's range."""
    return {m.group(1) for line in plan_text.splitlines() if (m := _STEP_FILE.match(line))}


_DOC_LINE = re.compile(r"^- `?(context/[\w./-]+\.md)`?:\s*(.*)$")


def doc_files(plan_text: str) -> set[str]:
    """The `context/` files the plan's `## Doc updates` change (a `none` line changes nothing): Build
    applies them after its last step."""
    files: set[str] = set()
    in_section = False
    for line in plan_text.splitlines():
        if line.startswith("## "):
            in_section = line == "## Doc updates"
            continue
        match = _DOC_LINE.match(line) if in_section else None
        if match is not None and match.group(2).strip().lower() not in ("", "none"):
            files.add(match.group(1))
    return files
