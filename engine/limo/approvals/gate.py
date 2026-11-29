from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from limo.agents.models import Run
from limo.approvals.models import STAGE_RESULT, Approval, Stage
from limo.approvals.repo import ApprovalRepo
from limo.projects.repo import ProjectRepo
from limo.runner.tickets import TicketBoard, TicketRef


class ApprovalGate:
    def __init__(self, repo: ApprovalRepo, projects: ProjectRepo, board: TicketBoard) -> None:
        self._repo = repo
        self._projects = projects
        self._board = board

    def before_success(self, run: Run) -> None:
        result = STAGE_RESULT.get(run.agent)
        if result is None or run.ticket is None:
            return
        project = self._projects.get_by_name(run.project)
        if project is None or project.approval_mode != "manual":
            return
        workspace = Path(project.workspace)
        states, _ = self._board.read(workspace, project.name, run.feature)
        if next((s.status for s in states if s.id == run.ticket), None) != result:
            return  # stage did not move the ticket to its result: failures stay as today
        self._board.set_status(
            TicketRef(workspace, project.name, run.feature, run.ticket), "awaiting_approval"
        )
        self._repo.add(
            Approval(
                run_id=run.id,
                feature=run.feature,
                ticket=run.ticket,
                stage=cast(Stage, run.agent),
                result_status=result,
                created_at=datetime.now(UTC).isoformat(),
                attempt=run.attempt,
            ),
            project.id,
        )
