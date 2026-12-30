from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from limo.store.db import connect


class _TicketSet:
    """A set of a project's tickets kept in one table (project_id, ticket, created_at)."""

    table: ClassVar[str]  # a constant of the subclass, never input

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def list(self, project_id: str) -> set[str]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                f"SELECT ticket FROM {self.table} WHERE project_id = ?",  # noqa: S608
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return {str(row[0]) for row in rows}

    def add(self, project_id: str, ticket: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                f"INSERT OR IGNORE INTO {self.table} (project_id, ticket, created_at) VALUES (?, ?, ?)",  # noqa: S608
                (project_id, ticket, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def remove(self, project_id: str, tickets: set[str]) -> None:
        conn = connect(self._db_path)
        try:
            conn.executemany(
                f"DELETE FROM {self.table} WHERE project_id = ? AND ticket = ?",  # noqa: S608
                [(project_id, t) for t in sorted(tickets)],
            )
            conn.commit()
        finally:
            conn.close()


class QueueRepo(_TicketSet):
    """Tickets a human queued for the runner (dropped on Planned). Only queued tickets get planned."""

    table = "queued_tickets"


class StartedRepo(_TicketSet):
    """Tickets a human started (Start build, Re-plan now): outside the active ticket limit until finished."""

    table = "started_tickets"
