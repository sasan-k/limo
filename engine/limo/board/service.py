import json
import re
import textwrap
from pathlib import Path

from limo.agents.service import RunService
from limo.board.models import Board, BoardTicket, ScenarioText, TicketDetail
from limo.common.constants import TICKET_STATUSES
from limo.common.errors import Conflict, NotFound
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.paths import plan_rel, rq_dir
from limo.runner.repo import NextTicketRepo
from limo.runner.tickets import TicketBoard

SC_TAG = re.compile(r"@(SC-\d+)\b")
SCENARIO_LINE = re.compile(r"Scenario( Outline)?:")


def scenario_blocks(feature: str) -> dict[str, str]:
    """Each @SC-n scenario of a .feature file (tags, title and steps), keyed by its SC id."""
    chunks: list[list[str]] = []
    prev_tag = False
    for line in feature.splitlines():
        s = line.strip()
        if not s:
            if chunks:
                chunks[-1].append(line)
            continue
        is_tag = s.startswith("@")
        if (is_tag and not prev_tag) or (SCENARIO_LINE.match(s) and not prev_tag) or not chunks:
            chunks.append([])
        chunks[-1].append(line)
        prev_tag = is_tag
    blocks: dict[str, str] = {}
    for chunk in chunks:
        tags = [m.group(1) for line in chunk if line.strip().startswith("@") for m in SC_TAG.finditer(line)]
        if len(tags) == 1:
            blocks[tags[0]] = textwrap.dedent("\n".join(chunk)).strip()
    return blocks


class BoardService:
    def __init__(
        self, projects: ProjectRepo, tickets: TicketBoard, runs: RunService, picks: NextTicketRepo
    ) -> None:
        self._projects = projects
        self._tickets = tickets
        self._runs = runs
        self._picks = picks

    def board(self, project_name: str) -> Board:
        project = self._project(project_name)
        tickets = self._board(project)
        pick = self._picks.get(project.id)
        todo = {t.id for t in tickets if t.status == "todo"}
        return Board(
            project=project.name,
            statuses=list(TICKET_STATUSES),
            tickets=tickets,
            next=pick if pick in todo else None,
        )

    def pick_next(self, project_name: str, ticket_id: str) -> Board:
        """Mark a ready todo ticket as the one the runner plans next (dropped on Planned)."""
        project = self._project(project_name)
        ticket = next((t for t in self._board(project) if t.id == ticket_id), None)
        if ticket is None:
            raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
        if ticket.status != "todo":
            raise Conflict(
                "ticket_not_todo", f"{ticket_id} is {ticket.status}; only a todo ticket can go next"
            )
        _, ready = self._tickets.read(Path(project.workspace), project.name)
        if ticket_id not in ready:
            waiting = ", ".join(ticket.depends_on)
            raise Conflict("ticket_not_ready", f"{ticket_id} waits on {waiting}")
        self._picks.set(project.id, ticket_id)
        return self.board(project_name)

    def unpick_next(self, project_name: str) -> Board:
        project = self._project(project_name)
        self._picks.clear(project.id)
        return self.board(project_name)

    def ticket(self, project_name: str, ticket_id: str) -> TicketDetail:
        project = self._project(project_name)
        ticket = next((t for t in self._board(project) if t.id == ticket_id), None)
        if ticket is None:
            raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
        workspace = Path(project.workspace)
        blocks: dict[str, str] = {}
        for feature in sorted((rq_dir(workspace, ticket.requirement) / "scenarios").glob("*.feature")):
            blocks.update(scenario_blocks(feature.read_text()))
        plan = workspace / plan_rel(ticket.id)
        return TicketDetail(
            ticket=ticket,
            scenarios=[ScenarioText(id=sc, text=blocks[sc]) for sc in ticket.scenarios if sc in blocks],
            plan=plan.read_text() if plan.is_file() else None,
            runs=self._runs.runs_for_ticket(project.id, ticket.id),
        )

    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _board(self, project: Project) -> list[BoardTicket]:
        rows = json.loads(self._tickets.board_json(Path(project.workspace), project.name))
        return [BoardTicket(**row) for row in rows]
