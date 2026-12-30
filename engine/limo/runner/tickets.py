import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from limo.common.errors import Conflict
from limo.executor.ports import Executor, ExecutorError
from limo.store.db import connect

STATUS_LINE = re.compile(
    r"^(TKT-\d+): status=(\S+) build_tries=(\d+) plan_tries=(\d+)"
    r"(?: part_of=(TKT-\d+))?(?: depends_on=(\S+))?",
    re.M,
)
READY_LINE = re.compile(r"^ready: (.*)$", re.M)


WORK = "work"


@dataclass(frozen=True)
class TicketRef:
    workspace: Path
    project: str
    ticket: str


@dataclass(frozen=True)
class TicketState:
    id: str
    status: str
    build_tries: int = 0
    plan_tries: int = 0
    part_of: str | None = None  # a part of a ticket Plan split across repos
    depends_on: tuple[str, ...] = ()

    @property
    def group(self) -> str:
        """A ticket and its parts count as one active ticket."""
        return self.part_of or self.id


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0] if lines else "fx failed"


class TicketBoard:
    def __init__(
        self,
        executor: Executor,
        fx_db: Path,
        timeout_s: float,
        on_change: Callable[[TicketRef, str], None] | None = None,
    ) -> None:
        """`on_change`: called with the ticket and its new status after the engine moved it."""
        self._on_change = on_change
        self._executor = executor
        self._fx_db = fx_db
        self._timeout_s = timeout_s

    def read(self, workspace: Path, project: str) -> tuple[list[TicketState], list[str]]:
        """Every ticket of the project (all requirement documents) and the ones ready to plan."""
        if not has_tickets(workspace):
            return [], []
        env = {"FX_DB": str(self._fx_db), "FX_SCOPE": project}
        target = WORK
        try:
            status = self._executor.run(["fx", "status", target], workspace, self._timeout_s, env=env)
            ready = self._executor.run(["fx", "ready", target], workspace, self._timeout_s, env=env)
        except ExecutorError as e:
            raise Conflict("map_invalid", _first_line(str(e))) from e
        for result in (status, ready):
            if result.code != 0:
                raise Conflict("map_invalid", _first_line(result.stderr))
        states = [
            TicketState(i, s, int(b), int(p), part or None, tuple(d.split(",")) if d else ())
            for i, s, b, p, part, d in STATUS_LINE.findall(status.stdout)
        ]
        match = READY_LINE.search(ready.stdout)
        ready_ids = [] if match is None or match.group(1).strip() == "-" else match.group(1).split()
        return states, ready_ids

    def _output(
        self, workspace: Path, project: str, args: list[str], extra: dict[str, str] | None = None
    ) -> str:
        env = {"FX_DB": str(self._fx_db), "FX_SCOPE": project, **(extra or {})}
        try:
            result = self._executor.run(["fx", *args], workspace, self._timeout_s, env=env)
        except ExecutorError as e:
            raise Conflict("map_invalid", _first_line(str(e))) from e
        if result.code != 0:
            raise Conflict("map_invalid", _first_line(result.stderr))
        return result.stdout

    def board_json(self, workspace: Path, project: str, archived: Literal["", "all", "only"] = "") -> str:
        """Every ticket (map + state) as JSON; an archived requirement's only with `archived` all or only."""
        if not has_tickets(workspace):
            return "[]"
        extra: dict[str, str] | None = {"FX_ARCHIVED": archived} if archived else None
        return self._output(workspace, project, ["board", WORK], extra)

    def archived(self, workspace: Path, project: str) -> set[str]:
        """Tickets of archived requirements: off the board, the runner and the inbox."""
        if not has_tickets(workspace):
            return set()
        stdout = self._output(workspace, project, ["tickets", WORK], {"FX_ARCHIVED": "only"})
        return {line.split("\t", 1)[0] for line in stdout.splitlines() if line.strip()}

    def finished(self, project: str) -> set[str]:
        """The project's done and abandoned tickets: nothing waits on them any more. Read from the board's
        table, no fx call."""
        conn = connect(self._fx_db)
        try:
            sql = "SELECT id FROM tickets WHERE scope = ? AND status IN ('done', 'abandoned')"
            rows = conn.execute(sql, (project,)).fetchall()
        finally:
            conn.close()
        return {str(r[0]) for r in rows}

    def titles(self, workspace: Path, project: str) -> dict[str, str]:
        if not has_tickets(workspace):
            return {}
        stdout = self._output(workspace, project, ["tickets", WORK])
        titles: dict[str, str] = {}
        for line in stdout.splitlines():
            ticket_id, sep, rest = line.partition("\t")
            if sep:
                titles[ticket_id] = rest.split("\t", 1)[0]
        return titles

    def _fx(self, ref: TicketRef, args: list[str]) -> None:
        self._output(ref.workspace, ref.project, args)

    def set_status(self, ref: TicketRef, status: str, reason: str, run_id: str | None = None) -> None:
        """Move the ticket; `reason` is kept in its history (why it moved, shown on the board); `run_id`:
        the run that decided it (a resolver run, also when a human picks its suggestion)."""
        extra = {"FX_MOVE_BY": "limo", "FX_MOVE_REASON": reason, "FX_MOVE_RUN": run_id or ""}
        self._output(ref.workspace, ref.project, ["set", WORK, ref.ticket, f"status={status}"], extra)
        if self._on_change is not None:
            self._on_change(ref, status)

    def retitle(self, ref: TicketRef, title: str) -> None:
        self._fx(ref, ["retitle", WORK, ref.ticket, title])

    def map_check(self, workspace: Path, project: str) -> str | None:
        """None when every map.yaml and scenario checks out, else the first failure line."""
        env = {"FX_DB": str(self._fx_db), "FX_SCOPE": project}
        try:
            result = self._executor.run(["fx", "map-check", WORK], workspace, self._timeout_s, env=env)
        except ExecutorError as e:
            return _first_line(str(e))
        if result.code == 0:
            return None
        failures = [line for line in result.stdout.splitlines() if line.startswith("FAIL ")]
        return failures[0] if failures else _first_line(result.stderr)


def has_tickets(workspace: Path) -> bool:
    return any((workspace / WORK / "requirements").glob("RQ-*/map.yaml"))
