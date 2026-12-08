"""Revise tickets: a human's feedback on a requirement's tickets, kept in feedback.md for spec to act on.

Before spec rewrites the tickets, the files it may drop (map.yaml, reqs.md, scenarios) are kept under
history/rev-n/, so `fx next-ids` still sees their ids and never hands them out again."""

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

FEEDBACK_FILE = "feedback.md"
HISTORY = "history"
BRIEFS = "tickets"
FEEDBACK_HEAD = re.compile(r"^## Feedback (\d+)\b", re.M)
KEPT = ("map.yaml", "reqs.md", "scenarios")


def add_feedback(folder: Path, text: str) -> int:
    """Append the feedback as `## Feedback n — <time>`; returns n (1 for the first)."""
    path = folder / FEEDBACK_FILE
    old = path.read_text() if path.is_file() else "# Feedback on the tickets\n"
    n = max((int(m.group(1)) for m in FEEDBACK_HEAD.finditer(old)), default=0) + 1
    at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    path.write_text(f"{old.rstrip()}\n\n## Feedback {n} — {at}\n{text.strip()}\n")
    return n


def keep_tickets(folder: Path, n: int) -> None:
    """Copy the files a revision may rewrite to history/rev-n/."""
    target = folder / HISTORY / f"rev-{n}"
    target.mkdir(parents=True, exist_ok=True)
    for name in KEPT:
        source = folder / name
        if source.is_dir():
            shutil.copytree(source, target / name, dirs_exist_ok=True)
        elif source.is_file():
            shutil.copy2(source, target / name)


def prune_briefs(folder: Path, tickets: set[str]) -> None:
    """Drop tickets/TKT-n.md of tickets the map no longer lists (a revision dropped them)."""
    for path in (folder / BRIEFS).glob("TKT-*.md"):
        if path.stem not in tickets:
            path.unlink()
