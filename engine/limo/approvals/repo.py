from pathlib import Path

from limo.approvals.models import Approval
from limo.store.db import connect


class ApprovalRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, approval: Approval, project_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO approvals"
                " (run_id, project_id, feature, ticket, stage, result_status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    approval.run_id,
                    project_id,
                    approval.feature,
                    approval.ticket,
                    approval.stage,
                    approval.result_status,
                    approval.created_at,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def pending(self, project_id: str, feature: str, ticket: str) -> Approval | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT run_id, feature, ticket, stage, result_status, created_at FROM approvals"
                " WHERE project_id = ? AND feature = ? AND ticket = ? AND decided_at IS NULL"
                " ORDER BY created_at DESC LIMIT 1",
                (project_id, feature, ticket),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else Approval(**dict(row))
