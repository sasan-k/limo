"""The reviewers set for a repo in Settings (host logins, one per line in the UI)."""

from pathlib import Path

from limo.store.db import connect


class ReviewerRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, repo: str) -> list[str]:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT reviewers FROM repo_reviewers WHERE project_id = ? AND repo = ?", (project_id, repo)
            ).fetchone()
        finally:
            conn.close()
        return [] if row is None else [r for r in str(row[0]).split(",") if r]

    def set(self, project_id: str, repo: str, reviewers: list[str]) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("DELETE FROM repo_reviewers WHERE project_id = ? AND repo = ?", (project_id, repo))
            if reviewers:
                conn.execute(
                    "INSERT INTO repo_reviewers (project_id, repo, reviewers) VALUES (?, ?, ?)",
                    (project_id, repo, ",".join(reviewers)),
                )
            conn.commit()
        finally:
            conn.close()
