import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from limo.store.db import connect

COLUMNS = (
    "id, project_id, repo, subject, branch, state, mr_number, mr_url, pushed_at, error, created_at,"
    " last_comment_id"
)


@dataclass(frozen=True)
class ArtifactBranch:
    """A branch carrying generated artifacts (an architecture snapshot, a requirement's files) to review."""

    id: int
    project_id: str
    repo: str
    subject: str  # 'architecture' or 'RQ-n'
    branch: str
    state: str  # open · merged · closed
    mr_number: int | None
    mr_url: str | None
    pushed_at: str | None
    error: str | None  # the last push's failure
    created_at: str
    last_comment_id: str | None = None  # the newest MR comment a feedback run has handled


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _record(row: sqlite3.Row) -> ArtifactBranch:
    return ArtifactBranch(**dict(row))


class ArtifactBranchRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def _write(self, sql: str, args: tuple[object, ...]) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def add(self, project_id: str, repo: str, subject: str, branch: str) -> ArtifactBranch:
        conn = connect(self._db_path)
        try:
            cur = conn.execute(
                "INSERT INTO artifact_branches (project_id, repo, subject, branch, state, created_at)"
                " VALUES (?, ?, ?, ?, 'open', ?)",
                (project_id, repo, subject, branch, _now()),
            )
            conn.commit()
            row = conn.execute(
                f"SELECT {COLUMNS} FROM artifact_branches WHERE id = ?",  # noqa: S608
                (cur.lastrowid,),
            ).fetchone()
        finally:
            conn.close()
        return _record(row)

    def latest(self, project_id: str, repo: str, subject: str) -> ArtifactBranch | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM artifact_branches"  # noqa: S608
                " WHERE project_id = ? AND repo = ? AND subject = ? ORDER BY id DESC LIMIT 1",
                (project_id, repo, subject),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else _record(row)

    def count(self, project_id: str, repo: str, subject: str) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM artifact_branches WHERE project_id = ? AND repo = ? AND subject = ?",
                (project_id, repo, subject),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def unmerged(self, project_id: str) -> list[ArtifactBranch]:
        """Each subject's latest branch whose review has not ended in a merge (open, or closed unmerged)."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                f"SELECT {COLUMNS} FROM artifact_branches a"  # noqa: S608
                " WHERE project_id = ? AND state != 'merged' AND id = (SELECT MAX(id)"
                " FROM artifact_branches b"
                " WHERE b.project_id = a.project_id AND b.repo = a.repo AND b.subject = a.subject)"
                " ORDER BY id",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return [_record(row) for row in rows]

    def set_pushed(self, branch_id: int, error: str | None) -> None:
        """A push finished: `error` None marks it pushed now, else keeps the failure to show."""
        if error is None:
            self._write(
                "UPDATE artifact_branches SET pushed_at = ?, error = NULL WHERE id = ?", (_now(), branch_id)
            )
        else:
            self._write("UPDATE artifact_branches SET error = ? WHERE id = ?", (error, branch_id))

    def set_mr(self, branch_id: int, number: int, url: str) -> None:
        self._write(
            "UPDATE artifact_branches SET mr_number = ?, mr_url = ?, state = 'open' WHERE id = ?",
            (number, url, branch_id),
        )

    def set_last_comment(self, branch_id: int, comment_id: str) -> None:
        self._write("UPDATE artifact_branches SET last_comment_id = ? WHERE id = ?", (comment_id, branch_id))

    def set_state(self, branch_id: int, state: str) -> None:
        self._write("UPDATE artifact_branches SET state = ? WHERE id = ?", (state, branch_id))

    def delete_subject(self, project_id: str, subject: str) -> None:
        self._write(
            "DELETE FROM artifact_branches WHERE project_id = ? AND subject = ?", (project_id, subject)
        )
