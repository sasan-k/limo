import json
from pathlib import Path

from limo.board.models import Board, BoardTicket
from limo.common.constants import TICKET_STATUSES
from limo.common.errors import NotFound
from limo.projects.repo import ProjectRepo
from limo.runner.tickets import TicketBoard


class BoardService:
    def __init__(self, projects: ProjectRepo, tickets: TicketBoard) -> None:
        self._projects = projects
        self._tickets = tickets

    def board(self, project_name: str) -> Board:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        rows = json.loads(self._tickets.board_json(Path(project.workspace), project.name))
        return Board(
            project=project.name,
            statuses=list(TICKET_STATUSES),
            tickets=[BoardTicket(**row) for row in rows],
        )
