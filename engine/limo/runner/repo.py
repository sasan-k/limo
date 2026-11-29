from datetime import UTC, datetime
from pathlib import Path

from limo.store.db import connect


class NextTicketRepo:
    """The ticket a human picked to plan next, at most one per project (dropped on Planned)."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str) -> str | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT ticket FROM next_tickets WHERE project_id = ?", (project_id,)
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else str(row[0])

    def set(self, project_id: str, ticket: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO next_tickets (project_id, ticket, created_at) VALUES (?, ?, ?)"
                " ON CONFLICT (project_id) DO UPDATE"
                " SET ticket = excluded.ticket, created_at = excluded.created_at",
                (project_id, ticket, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def clear(self, project_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("DELETE FROM next_tickets WHERE project_id = ?", (project_id,))
            conn.commit()
        finally:
            conn.close()
