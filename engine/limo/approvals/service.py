from pathlib import Path

from limo.approvals.models import STAGE_INPUT, Approval, PendingApproval, Rejected, Rejection, Stage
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

    def pending(self, project_name: str, ticket: str) -> Approval:
        project = self._project(project_name)
        approval = self._repo.pending(project.id, ticket)
        if approval is None:
            raise NotFound("approval_not_found", f"{ticket} is not awaiting approval")
        return approval

    def held_stage(self, project_name: str, ticket: str) -> Stage | None:
        approval = self._repo.pending(self._project(project_name).id, ticket)
        return None if approval is None else approval.stage

    def pending_all(self) -> list[PendingApproval]:
        """Every undecided approval of every project, oldest first (Inbox)."""
        return self._repo.pending_all()

    def close_for(self, project_id: str, tickets: set[str]) -> None:
        """A finished ticket's approval needs no decision any more."""
        for approval in self._repo.undecided(project_id):
            if approval.ticket in tickets:
                self._repo.decide(approval.run_id, None, "the ticket finished before a decision")

    def _decidable(self, project: Project, ticket: str) -> Approval:
        approval = self._repo.pending(project.id, ticket)
        if approval is None:
            raise Conflict("not_awaiting_approval", f"{ticket} is not awaiting approval")
        return approval

    def approve(self, project_name: str, ticket: str) -> Approval:
        project = self._project(project_name)
        approval = self._decidable(project, ticket)
        self._board.set_status(
            TicketRef(Path(project.workspace), project.name, ticket),
            approval.result_status,
            f"You approved its {approval.stage} in the Inbox",
        )
        self._repo.decide(approval.run_id, "approved", None)
        return approval

    def reject(self, project_name: str, ticket: str, note: str) -> Rejection:
        project = self._project(project_name)
        approval = self._decidable(project, ticket)
        escalate = approval.attempt >= self._attempt_limit
        self._repo.decide(approval.run_id, "escalated" if escalate else "rejected", note)
        return Rejection(project, approval, escalate)

    def send_back(self, project_name: str, ticket: str, note: str) -> Project:
        """The QA proof was not good enough: the ticket goes back to Build (which gets the note)."""
        project = self._project(project_name)
        approval = self._decidable(project, ticket)
        self._repo.decide(approval.run_id, "rerun", note)
        ref = TicketRef(Path(project.workspace), project.name, ticket)
        self._board.set_status(ref, "planned", f"You sent it back after QA: {note}")
        return project

    def take_rerun(self, project: Project, skip: set[str]) -> Rejected | None:
        """First rejected stage whose ticket is not held; its ticket goes back to the stage's input status."""
        for row in self._repo.rejected(project.id):
            if row.ticket in skip:
                continue
            ref = TicketRef(Path(project.workspace), project.name, row.ticket)
            self._board.set_status(
                ref, STAGE_INPUT[row.stage], f"You rejected its {row.stage}: it runs again"
            )
            self._repo.mark_rerun(row.run_id)
            return row
        return None
