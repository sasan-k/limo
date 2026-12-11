from dataclasses import dataclass
from pathlib import Path

from limo.store.db import connect


@dataclass(frozen=True)
class RequirementRow:
    id: str
    status: str
    title: str | None
    error: str | None
    created_at: str
    archived_at: str | None = None
    archived_closed: str | None = None  # JSON: what archiving closed on the repo host


class RequirementRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, project_id: str, requirement: str, created_at: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO requirements (project_id, id, status, created_at) VALUES (?, ?, 'new', ?)",
                (project_id, requirement, created_at),
            )
            conn.commit()
        finally:
            conn.close()

    def list(self, project_id: str) -> list[RequirementRow]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, status, title, error, created_at, archived_at, archived_closed"
                " FROM requirements WHERE project_id = ?"
                " ORDER BY CAST(SUBSTR(id, 4) AS INTEGER)",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return [RequirementRow(**dict(row)) for row in rows]

    def get(self, project_id: str, requirement: str) -> RequirementRow | None:
        return next((row for row in self.list(project_id) if row.id == requirement), None)

    def set_status(self, project_id: str, requirement: str, status: str, error: str | None = None) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE requirements SET status = ?, error = ? WHERE project_id = ? AND id = ?",
                (status, error, project_id, requirement),
            )
            conn.commit()
        finally:
            conn.close()

    def set_title(self, project_id: str, requirement: str, title: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE requirements SET title = ? WHERE project_id = ? AND id = ?",
                (title, project_id, requirement),
            )
            conn.commit()
        finally:
            conn.close()

    def set_archived(
        self, project_id: str, requirement: str, archived_at: str | None, closed: str | None = None
    ) -> None:
        """Archive (`archived_at` set, with what was closed on the host) or restore (None)."""
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE requirements SET archived_at = ?, archived_closed = ?"
                " WHERE project_id = ? AND id = ?",
                (archived_at, closed, project_id, requirement),
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, project_id: str, requirement: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "DELETE FROM requirements WHERE project_id = ? AND id = ?", (project_id, requirement)
            )
            conn.commit()
        finally:
            conn.close()
