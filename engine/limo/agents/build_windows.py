"""Long builds run as several fresh agent sessions, one per window of plan steps, so no session carries the
whole build's tool history (every turn re-sends it). Sessions hand over through a progress file."""

import re
from dataclasses import dataclass
from pathlib import Path

from limo.requirements.paths import WORK

_RUN = re.compile(r"^run:\s*(\S+)", re.MULTILINE)
_STEP = re.compile(r"^### (STEP-(\d+))\b[\s:.—–-]*(.*)$")


@dataclass(frozen=True)
class Window:
    first: str
    last: str
    final: bool

    def task(self, progress: str) -> str:
        line = f"window={self.first}..{self.last}"
        if self.final:
            return f"{line} final\nprogress: {progress} (earlier windows; read it first)"
        return f"{line}\nprogress: {progress} (append your steps; read it first if it exists)"


def progress_rel(ticket: str) -> str:
    return f"{WORK}/reports/{ticket}-build-progress.md"


def _steps(plan_text: str) -> list[tuple[str, int]]:
    steps: list[tuple[str, int]] = []
    in_section = False
    for line in plan_text.splitlines():
        if line.startswith("## "):
            in_section = line == "## Steps"
            continue
        match = _STEP.match(line) if in_section else None
        if match is not None:
            steps.append((match.group(1), int(match.group(2))))
    return steps


def windows(plan_text: str, size: int) -> list[Window]:
    """Windows of a `run: all` / `run: from-STEP-n` build longer than `size` steps; [] means one session."""
    found = _RUN.search(plan_text)
    mode = found.group(1) if found else "all"
    steps = _steps(plan_text)
    if mode.startswith("from-STEP-") and mode.removeprefix("from-STEP-").isdigit():
        start = int(mode.removeprefix("from-STEP-"))
        steps = [s for s in steps if s[1] >= start]
    elif mode != "all":
        return []
    if size <= 0 or len(steps) <= size:
        return []
    names = [name for name, _ in steps]
    chunks = [names[i : i + size] for i in range(0, len(names), size)]
    return [Window(c[0], c[-1], i == len(chunks) - 1) for i, c in enumerate(chunks)]


def window_passed(progress: Path, window: Window) -> bool:
    """The session recorded the window's last step as passed: a `- STEP-n ✅` line in the progress file."""
    if not progress.is_file():
        return False
    return any(line.startswith(f"- {window.last} ✅") for line in progress.read_text().splitlines())


def plan_steps(plan_text: str) -> list[tuple[str, str, bool]]:
    """The plan's steps as (STEP-n, title, done earlier): with `run: from-STEP-n`, the steps before n
    passed in an earlier build."""
    found = _RUN.search(plan_text)
    mode = found.group(1) if found else "all"
    start = int(mode.removeprefix("from-STEP-")) if mode.removeprefix("from-STEP-").isdigit() else 0
    out: list[tuple[str, str, bool]] = []
    in_section = False
    for line in plan_text.splitlines():
        if line.startswith("## "):
            in_section = line == "## Steps"
            continue
        match = _STEP.match(line) if in_section else None
        if match is not None:
            out.append((match.group(1), match.group(3).strip(), int(match.group(2)) < start))
    return out
