"""Requirement documents and their tickets, as cost sees them (a limo.cost.ports.RequirementIndex)."""

import json
from pathlib import Path

from limo.cost.ports import RequirementInfo
from limo.projects.models import Project
from limo.requirements.repo import RequirementRepo
from limo.runner.tickets import TicketBoard


class BoardRequirementIndex:
    def __init__(self, board: TicketBoard, requirements: RequirementRepo) -> None:
        self._board = board
        self._requirements = requirements

    def ticket_requirements(self, project: Project) -> dict[str, str]:
        rows = json.loads(self._board.board_json(Path(project.workspace), project.name, "all"))
        return {row["id"]: row["requirement"] for row in rows}

    def requirements(self, project: Project) -> list[RequirementInfo]:
        return [
            RequirementInfo(id=row.id, title=row.title or "", status=row.status)
            for row in self._requirements.list(project.id)
        ]
