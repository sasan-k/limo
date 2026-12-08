from dataclasses import dataclass
from pathlib import Path

from limo.store.db import connect


@dataclass(frozen=True)
class IssueRow:
    ticket: str
    number: int
    url: str
    status: str
    body_hash: str = ""
    comment_id: str = ""  # set when the ticket adopted an imported issue: the comment that carries its status


class IssueRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def for_project(self, project_id: str) -> dict[str, IssueRow]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT ticket, number, url, status, body_hash, comment_id FROM issues WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return {row["ticket"]: IssueRow(**dict(row)) for row in rows}

    def add(self, project_id: str, row: IssueRow) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO issues (project_id, ticket, number, url, status, body_hash, comment_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, row.ticket, row.number, row.url, row.status, row.body_hash, row.comment_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_status(self, project_id: str, ticket: str, status: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE issues SET status = ? WHERE project_id = ? AND ticket = ?",
                (status, project_id, ticket),
            )
            conn.commit()
        finally:
            conn.close()

    def set_body_hash(self, project_id: str, ticket: str, body_hash: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE issues SET body_hash = ? WHERE project_id = ? AND ticket = ?",
                (body_hash, project_id, ticket),
            )
            conn.commit()
        finally:
            conn.close()
