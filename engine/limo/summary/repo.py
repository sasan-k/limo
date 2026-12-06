from dataclasses import dataclass
from pathlib import Path

from limo.store.db import connect


@dataclass(frozen=True)
class SummaryRow:
    text: str
    model: str
    cost_micros: int
    created_at: str


class SummaryRepo:
    """The latest summary of each ticket (ticket_summaries); a new one replaces it."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, ticket: str) -> SummaryRow | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT text, model, cost_micros, created_at FROM ticket_summaries"
                " WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else SummaryRow(**dict(row))

    def put(self, project_id: str, ticket: str, row: SummaryRow) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO ticket_summaries (project_id, ticket, text, model, cost_micros, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, ticket) DO UPDATE SET"
                " text = excluded.text, model = excluded.model, cost_micros = excluded.cost_micros,"
                " created_at = excluded.created_at",
                (project_id, ticket, row.text, row.model, row.cost_micros, row.created_at),
            )
            conn.commit()
        finally:
            conn.close()
