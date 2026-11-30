import sqlite3
from pathlib import Path

from limo.common.errors import Conflict
from limo.projects.models import Project, Repo
from limo.store.db import connect


class ProjectRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def insert(self, p: Project) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO projects"
                " (id, name, git_url, host, status, default_branch, workspace, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (p.id, p.name, p.git_url, p.host, p.status, p.default_branch, p.workspace, p.created_at),
            )
            conn.commit()
        except sqlite3.IntegrityError as e:
            raise Conflict("project_exists", "project already exists") from e
        finally:
            conn.close()

    def set_approval_mode(self, name: str, mode: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE projects SET approval_mode = ? WHERE name = ?", (mode, name))
            conn.commit()
        finally:
            conn.close()

    def set_default_branch(self, name: str, branch: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE projects SET default_branch = ? WHERE name = ?", (branch, name))
            conn.commit()
        finally:
            conn.close()

    def delete(self, project_id: str) -> None:
        """The project and every row that belongs to it (its runs' rows first), in one transaction."""
        conn = connect(self._db_path)
        try:
            run_tables = _referencing(conn, "runs")
            for table in _referencing(conn, "projects"):
                if table != "runs" and table not in run_tables:
                    conn.execute(f"DELETE FROM {table} WHERE project_id = ?", (project_id,))  # noqa: S608
            for table in run_tables:
                conn.execute(
                    f"DELETE FROM {table} WHERE run_id IN (SELECT id FROM runs WHERE project_id = ?)",  # noqa: S608
                    (project_id,),
                )
            conn.execute("DELETE FROM runs WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            conn.commit()
        finally:
            conn.close()

    def get_by_id(self, project_id: str) -> Project | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        finally:
            conn.close()
        return None if row is None else Project(**dict(row))

    def get_by_name(self, name: str) -> Project | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
        finally:
            conn.close()
        return None if row is None else Project(**dict(row))

    def list_all(self) -> list[Project]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute("SELECT * FROM projects ORDER BY created_at, name").fetchall()
        finally:
            conn.close()
        return [Project(**dict(row)) for row in rows]


class RepoRepo:
    """A project's repos beyond its own clone."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def insert(self, project_id: str, repo: Repo) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO repos (project_id, name, git_url, host, default_branch, workspace, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    repo.name,
                    repo.git_url,
                    repo.host,
                    repo.default_branch,
                    repo.workspace,
                    repo.created_at,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError as e:
            raise Conflict("repo_exists", f"repo {repo.name} already exists") from e
        finally:
            conn.close()

    def list(self, project_id: str) -> list[Repo]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT name, git_url, host, default_branch, workspace, created_at FROM repos"
                " WHERE project_id = ? ORDER BY created_at, name",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return [Repo(**dict(row)) for row in rows]

    def set_default_branch(self, project_id: str, name: str, branch: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE repos SET default_branch = ? WHERE project_id = ? AND name = ?",
                (branch, project_id, name),
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, project_id: str, name: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("DELETE FROM repos WHERE project_id = ? AND name = ?", (project_id, name))
            conn.commit()
        finally:
            conn.close()


def _referencing(conn: sqlite3.Connection, parent: str) -> list[str]:
    """Tables with a foreign key to `parent` (names come from the schema, never from input)."""
    tables = [str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return [
        table
        for table in tables
        if any(fk[2] == parent for fk in conn.execute(f"PRAGMA foreign_key_list({table})"))
    ]
