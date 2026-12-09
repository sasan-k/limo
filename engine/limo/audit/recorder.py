import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ContextAudit:
    """Writes each agent session's events to `<dir>/<run_id>.jsonl` while enabled. Off by default; the
    switch is in memory, so it can be flipped while the engine runs and resets to the setting on restart."""

    def __init__(self, directory: Path, enabled: bool = False) -> None:
        self._dir = directory
        self._enabled = enabled
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def prune(self, days: int) -> int:
        """Delete transcripts last written more than `days` ago; returns how many."""
        if not self._dir.is_dir():
            return 0
        cutoff = time.time() - days * 86400
        old = [p for p in self._dir.glob("*.jsonl") if p.stat().st_mtime < cutoff]
        for p in old:
            p.unlink(missing_ok=True)
        return len(old)

    def path(self, run_id: str) -> Path:
        return self._dir / f"{run_id}.jsonl"

    def session(self, run_id: str, header: dict[str, Any]) -> "AuditSession | None":
        """Start one session's transcript (appended: a windowed build has several); None while disabled."""
        if not self._enabled:
            return None
        self._dir.mkdir(parents=True, exist_ok=True)
        session = AuditSession(self.path(run_id), self._lock)
        session.write({"type": "limo.session", "at": datetime.now(UTC).isoformat(), **header})
        return session


class AuditSession:
    def __init__(self, path: Path, lock: threading.Lock) -> None:
        self._path = path
        self._lock = lock

    def write(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False, default=str)
        with self._lock, self._path.open("a") as f:
            f.write(line + "\n")
