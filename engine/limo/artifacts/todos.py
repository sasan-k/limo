"""Review to-dos: what a feedback run left for the human. Open until marked done."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from limo.store.db import connect

COLUMNS = "t.id, p.name AS project, t.repo, t.subject, t.body, t.link, t.created_at"


@dataclass(frozen=True)
class ReviewTodo:
    id: str
    project: str
    repo: str
    subject: str  # 'architecture', 'RQ-n', or 'TKT-n' (a ticket fix pass's ❓ item)
    body: str
    link: str | None  # the MR
    created_at: str


@dataclass(frozen=True)
class TodoSubject:
    project_id: str
    repo: str
    subject: str


class ReviewTodoRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def _rows(self, where: str, args: tuple[object, ...]) -> list[ReviewTodo]:
        conn = connect(self._db_path)
        try:
            rows: list[sqlite3.Row] = conn.execute(
                f"SELECT {COLUMNS} FROM review_todos t JOIN projects p ON p.id = t.project_id"  # noqa: S608
                f" WHERE t.done_at IS NULL{where} ORDER BY t.created_at, t.id",
                args,
            ).fetchall()
        finally:
            conn.close()
        return [ReviewTodo(**dict(row)) for row in rows]

    def add(self, at: TodoSubject, bodies: list[str], link: str | None) -> None:
        now = datetime.now(UTC).isoformat()
        conn = connect(self._db_path)
        try:
            conn.executemany(
                "INSERT INTO review_todos (id, project_id, repo, subject, body, link, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(uuid4().hex, at.project_id, at.repo, at.subject, body, link, now) for body in bodies],
            )
            conn.commit()
        finally:
            conn.close()

    def open_for(self, at: TodoSubject) -> list[ReviewTodo]:
        return self._rows(
            " AND t.project_id = ? AND t.repo = ? AND t.subject = ?", (at.project_id, at.repo, at.subject)
        )

    def open_all(self) -> list[ReviewTodo]:
        return self._rows("", ())

    def close_subjects(self, project_id: str, subjects: set[str]) -> None:
        for todo in self._rows(" AND t.project_id = ?", (project_id,)):
            if todo.subject in subjects:
                self.done(todo.id)

    def is_open(self, todo_id: str) -> bool:
        return bool(self._rows(" AND t.id = ?", (todo_id,)))

    def done(self, todo_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE review_todos SET done_at = ? WHERE id = ?", (datetime.now(UTC).isoformat(), todo_id)
            )
            conn.commit()
        finally:
            conn.close()
