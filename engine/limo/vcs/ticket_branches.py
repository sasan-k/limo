"""Tickets that continue a branch already started on an imported issue, instead of their own limo/TKT-n."""

from dataclasses import dataclass
from pathlib import Path

from limo.store.db import connect


@dataclass(frozen=True)
class ContinuedBranch:
    branch: str
    pr: int = 0  # the branch's MR/PR that existed before: the ticket takes it over (0: none)


class TicketBranchRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, project_id: str, ticket: str) -> ContinuedBranch | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT branch, pr FROM ticket_branches WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return ContinuedBranch(str(row["branch"]), int(row["pr"])) if row else None

    def set_for_requirement(
        self, project_id: str, requirement: str, tickets: dict[str, ContinuedBranch]
    ) -> None:
        """The requirement's continuing tickets are now `tickets` (spec ran again: it may name another)."""
        conn = connect(self._db_path)
        try:
            conn.execute(
                "DELETE FROM ticket_branches WHERE project_id = ? AND requirement = ?",
                (project_id, requirement),
            )
            conn.executemany(
                "INSERT OR REPLACE INTO ticket_branches (project_id, ticket, requirement, branch, pr)"
                " VALUES (?, ?, ?, ?, ?)",
                [(project_id, t, requirement, c.branch, c.pr) for t, c in tickets.items()],
            )
            conn.commit()
        finally:
            conn.close()
