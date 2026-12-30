from dataclasses import dataclass
from pathlib import Path

from limo.store.db import connect


@dataclass(frozen=True)
class CheckRow:
    round: int = 0
    fails: int = 0
    fix: str | None = None
    cleared: bool = False
    docs: str | None = None


class CheckRepo:
    """Where each ticket stands with QA and Docs (migration 060)."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, ticket: str) -> CheckRow:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT round, fails, fix, cleared, docs FROM ticket_checks"
                " WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return CheckRow()
        return CheckRow(row["round"], row["fails"], row["fix"], bool(row["cleared"]), row["docs"])

    def save(self, project_id: str, ticket: str, row: CheckRow) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO ticket_checks (project_id, ticket, round, fails, fix, cleared, docs)"
                " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, ticket) DO UPDATE SET"
                " round = excluded.round, fails = excluded.fails, fix = excluded.fix,"
                " cleared = excluded.cleared, docs = excluded.docs",
                (project_id, ticket, row.round, row.fails, row.fix, int(row.cleared), row.docs),
            )
            conn.commit()
        finally:
            conn.close()
