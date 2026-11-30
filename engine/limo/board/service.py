import json
from pathlib import Path
from typing import Any

from limo.board.models import Board, BoardFeature, BoardTicket
from limo.board.search import scenario_texts, ticket_haystack
from limo.common.constants import TICKET_STATUSES
from limo.common.errors import NotFound
from limo.projects.repo import ProjectRepo
from limo.runner.tickets import TicketBoard


class BoardService:
    def __init__(self, projects: ProjectRepo, tickets: TicketBoard) -> None:
        self._projects = projects
        self._tickets = tickets

    def board(self, project_name: str, requirement: str | None = None, text: str | None = None) -> Board:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        workspace = Path(project.workspace)
        names = sorted(p.parent.name for p in (workspace / "work").glob("*/map.yaml"))
        needle = (text or "").strip().casefold()
        features = [
            self._feature(workspace, project.name, name, needle)
            for name in names
            if requirement is None or name == requirement
        ]
        return Board(
            project=project.name, statuses=list(TICKET_STATUSES), requirements=names, features=features
        )

    def _feature(self, workspace: Path, project: str, name: str, needle: str) -> BoardFeature:
        rows: list[dict[str, Any]] = json.loads(self._tickets.board_json(workspace, project, name))
        if needle:
            feature_dir = workspace / "work" / name
            scenarios = scenario_texts(feature_dir)
            rows = [t for t in rows if needle in ticket_haystack(feature_dir, t, scenarios)]
        return BoardFeature(name=name, tickets=[BoardTicket(**t) for t in rows])
