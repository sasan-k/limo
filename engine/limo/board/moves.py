"""A ticket's status history: every `fx set` that changed its status, with who and why (ticket_moves)."""

from pathlib import Path

from limo.board.models import TicketMove
from limo.store.db import connect

_LATEST = " WHERE rowid IN (SELECT MAX(rowid) FROM ticket_moves WHERE scope = ? GROUP BY id)"
_WITH_RUN = " WHERE scope = ? AND run_id IS NOT NULL AND run_id != '' ORDER BY rowid"
_SELECT = "SELECT id, at, from_status, to_status, by, run_id, reason FROM ticket_moves"


def _move(row: dict[str, str | None]) -> TicketMove:
    by = str(row["by"])
    reason = str(row["reason"] or "")
    if not reason:  # an agent's own `fx set` (its run finished the stage) or a hand-run fx command
        reason = "Set by hand with fx" if by == "fx" else f"The {by} run finished and moved it"
    return TicketMove(
        at=str(row["at"]),
        from_status=str(row["from_status"]),
        to_status=str(row["to_status"]),
        by=by,
        run_id=row["run_id"],
        reason=reason,
    )


class MoveRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def for_ticket(self, scope: str, ticket: str) -> list[TicketMove]:
        """Newest first."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                _SELECT + " WHERE scope = ? AND id = ? ORDER BY rowid DESC",
                (scope, ticket),
            ).fetchall()
        finally:
            conn.close()
        return [_move(dict(row)) for row in rows]

    def by_run(self, scope: str) -> dict[str, list[TicketMove]]:
        """Moves a run decided (a resolver action, or a human pick of its suggestion), oldest first."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(_SELECT + _WITH_RUN, (scope,)).fetchall()
        finally:
            conn.close()
        found: dict[str, list[TicketMove]] = {}
        for row in rows:
            found.setdefault(str(row["run_id"]), []).append(_move(dict(row)))
        return found

    def latest_by_ticket(self, scope: str) -> dict[str, TicketMove]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                _SELECT + _LATEST,
                (scope,),
            ).fetchall()
        finally:
            conn.close()
        return {str(row["id"]): _move(dict(row)) for row in rows}
