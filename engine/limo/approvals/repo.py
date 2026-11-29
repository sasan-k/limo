from datetime import UTC, datetime
from pathlib import Path

from limo.approvals.models import Approval, Decision, PendingApproval, Rejected
from limo.store.db import connect


class ApprovalRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, approval: Approval, project_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO approvals"
                " (run_id, project_id, feature, ticket, stage, result_status, created_at, attempt)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    approval.run_id,
                    project_id,
                    approval.feature,
                    approval.ticket,
                    approval.stage,
                    approval.result_status,
                    approval.created_at,
                    approval.attempt,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def pending(self, project_id: str, feature: str, ticket: str) -> Approval | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT run_id, feature, ticket, stage, result_status, created_at, attempt FROM approvals"
                " WHERE project_id = ? AND feature = ? AND ticket = ? AND decided_at IS NULL"
                " ORDER BY created_at DESC LIMIT 1",
                (project_id, feature, ticket),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else Approval(**dict(row))

    def pending_all(self) -> list[PendingApproval]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT p.name AS project, a.run_id, a.feature, a.ticket, a.stage, a.result_status,"
                " a.created_at, a.attempt"
                " FROM approvals a JOIN projects p ON p.id = a.project_id"
                " WHERE a.decided_at IS NULL ORDER BY a.created_at, a.run_id"
            ).fetchall()
        finally:
            conn.close()
        return [PendingApproval(**dict(r)) for r in rows]

    def decide(self, run_id: str, decision: Decision, note: str | None) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE approvals SET decision = ?, note = ?, decided_at = ?"
                " WHERE run_id = ? AND decided_at IS NULL",
                (decision, note, datetime.now(UTC).isoformat(), run_id),
            )
            conn.commit()
        finally:
            conn.close()

    def rejected(self, project_id: str, feature: str) -> list[Rejected]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT run_id, ticket, stage, note FROM approvals"
                " WHERE project_id = ? AND feature = ? AND decision = 'rejected' ORDER BY decided_at",
                (project_id, feature),
            ).fetchall()
        finally:
            conn.close()
        return [Rejected(**dict(r)) for r in rows]

    def mark_rerun(self, run_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE approvals SET decision = 'rerun' WHERE run_id = ? AND decision = 'rejected'",
                (run_id,),
            )
            conn.commit()
        finally:
            conn.close()
