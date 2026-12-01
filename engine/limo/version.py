"""Which commit the engine runs: the factory checkout's HEAD when it started, and whether the checkout has
moved on since (a pull without a restart: the engine still runs the old code)."""

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel


class EngineVersion(BaseModel):
    commit: str | None  # HEAD at start; None outside a git checkout
    started_at: str
    checkout: str | None  # HEAD now
    stale: bool  # the checkout moved on: restart the engine to run it


def head_commit(root: Path) -> str | None:
    """HEAD of the git checkout at `root`, read from .git files (no git process)."""
    try:
        git = root / ".git"
        if git.is_file():  # a worktree: `gitdir: <path>`
            git = Path(git.read_text().split(":", 1)[1].strip())
        common = git / (git / "commondir").read_text().strip() if (git / "commondir").is_file() else git
        head = (git / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head
        ref = head.removeprefix("ref: ")
        loose = common / ref
        if loose.is_file():
            return loose.read_text().strip()
        packed = (common / "packed-refs").read_text().splitlines()
        return next((line.split()[0] for line in packed if line.endswith(f" {ref}")), None)
    except OSError:
        return None


class VersionInfo:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._commit = head_commit(root)
        self._started_at = datetime.now(UTC).isoformat()

    def get(self) -> EngineVersion:
        now = head_commit(self._root)
        stale = None not in (self._commit, now) and now != self._commit
        return EngineVersion(commit=self._commit, started_at=self._started_at, checkout=now, stale=stale)
