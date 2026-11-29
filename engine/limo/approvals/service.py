from pathlib import Path

from limo.approvals.models import STAGE_INPUT, Approval, PendingApproval, Rejected, Rejection
from limo.approvals.repo import ApprovalRepo
from limo.common.errors import Conflict, NotFound
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.runner.tickets import TicketBoard, TicketRef


class ApprovalService:
    def __init__(
        self, repo: ApprovalRepo, projects: ProjectRepo, board: TicketBoard, attempt_limit: int
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._board = board
        self._attempt_limit = attempt_limit

    def _project(self, project_name: str) -> Project:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        return project

    def pending(self, project_name: str, feature: str, ticket: str) -> Approval:
        project = self._project(project_name)
        approval = self._repo.pending(project.id, feature, ticket)
        if approval is None:
            raise NotFound("approval_not_found", f"{ticket} is not awaiting approval")
        return approval

    def pending_all(self) -> list[PendingApproval]:
        """Every undecided approval of every project, oldest first (Inbox)."""
        return self._repo.pending_all()

    def _decidable(self, project: Project, feature: str, ticket: str) -> Approval:
        approval = self._repo.pending(project.id, feature, ticket)
        if approval is None:
            raise Conflict("not_awaiting_approval", f"{ticket} is not awaiting approval")
        return approval

    def approve(self, project_name: str, feature: str, ticket: str) -> Approval:
        project = self._project(project_name)
        approval = self._decidable(project, feature, ticket)
        self._board.set_status(
            TicketRef(Path(project.workspace), project.name, feature, ticket), approval.result_status
        )
        self._repo.decide(approval.run_id, "approved", None)
        return approval

    def reject(self, project_name: str, feature: str, ticket: str, note: str) -> Rejection:
        project = self._project(project_name)
        approval = self._decidable(project, feature, ticket)
        escalate = approval.attempt >= self._attempt_limit
        self._repo.decide(approval.run_id, "escalated" if escalate else "rejected", note)
        return Rejection(project, approval, escalate)

    def take_rerun(self, project: Project, feature: str, skip: set[str]) -> Rejected | None:
        """First rejected stage whose ticket is not held; its ticket goes back to the stage's input status."""
        for row in self._repo.rejected(project.id, feature):
            if row.ticket in skip:
                continue
            ref = TicketRef(Path(project.workspace), project.name, feature, row.ticket)
            self._board.set_status(ref, STAGE_INPUT[row.stage])
            self._repo.mark_rerun(row.run_id)
            return row
        return None
