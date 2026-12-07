"""Per-repo settings: the reviewers (host logins), the labels put on the repo's MRs and whether they open
with auto-merge on."""

from pathlib import Path

from limo.store.db import connect

SEPARATOR = "\n"  # labels may hold commas and spaces, never a newline


class _RepoList:
    """One list per (project, repo), stored as one text column."""

    def __init__(self, db_path: Path, table: str, column: str) -> None:
        self._db_path = db_path
        self._table = table
        self._column = column

    def get(self, project_id: str, repo: str) -> list[str]:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                f"SELECT {self._column} FROM {self._table} WHERE project_id = ? AND repo = ?",  # noqa: S608
                (project_id, repo),
            ).fetchone()
        finally:
            conn.close()
        return [] if row is None else [r for r in str(row[0]).replace(",", SEPARATOR).split(SEPARATOR) if r]

    def set(self, project_id: str, repo: str, items: list[str]) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                f"DELETE FROM {self._table} WHERE project_id = ? AND repo = ?",  # noqa: S608
                (project_id, repo),
            )
            if items:
                conn.execute(
                    f"INSERT INTO {self._table} (project_id, repo, {self._column}) VALUES (?, ?, ?)",  # noqa: S608
                    (project_id, repo, SEPARATOR.join(items)),
                )
            conn.commit()
        finally:
            conn.close()


class ReviewerRepo(_RepoList):
    """The reviewers set for a repo in Settings (host logins)."""

    def __init__(self, db_path: Path) -> None:
        super().__init__(db_path, "repo_reviewers", "reviewers")


class LabelRepo(_RepoList):
    """The labels set for a repo in Settings: put on every MR Limo opens in it."""

    def __init__(self, db_path: Path) -> None:
        super().__init__(db_path, "repo_labels", "labels")


class AutoMergeRepo:
    """The repos whose MRs/PRs Limo opens with auto-merge on (Settings); off unless set."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, repo: str) -> bool:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT 1 FROM repo_auto_merge WHERE project_id = ? AND repo = ?", (project_id, repo)
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def set(self, project_id: str, repo: str, on: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("DELETE FROM repo_auto_merge WHERE project_id = ? AND repo = ?", (project_id, repo))
            if on:
                conn.execute(
                    "INSERT INTO repo_auto_merge (project_id, repo) VALUES (?, ?)", (project_id, repo)
                )
            conn.commit()
        finally:
            conn.close()
