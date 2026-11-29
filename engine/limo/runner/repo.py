from datetime import UTC, datetime
from pathlib import Path

from limo.store.db import connect


class QueueRepo:
    """Tickets a human queued for the runner (dropped on Planned). Only queued tickets get planned."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def list(self, project_id: str) -> set[str]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT ticket FROM queued_tickets WHERE project_id = ?", (project_id,)
            ).fetchall()
        finally:
            conn.close()
        return {str(row[0]) for row in rows}

    def add(self, project_id: str, ticket: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO queued_tickets (project_id, ticket, created_at) VALUES (?, ?, ?)",
                (project_id, ticket, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def remove(self, project_id: str, tickets: set[str]) -> None:
        conn = connect(self._db_path)
        try:
            conn.executemany(
                "DELETE FROM queued_tickets WHERE project_id = ? AND ticket = ?",
                [(project_id, t) for t in sorted(tickets)],
            )
            conn.commit()
        finally:
            conn.close()
