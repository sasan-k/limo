import json
import re
import textwrap
from pathlib import Path

from limo.agents.plan_context import BATCH
from limo.agents.service import RunService
from limo.board.models import BatchPlan, Board, BoardTicket, ScenarioText, TicketDetail, TicketIssue, TicketMr
from limo.board.moves import MoveRepo
from limo.common.constants import TICKET_STATUSES
from limo.common.errors import Conflict, NotFound
from limo.hosts.issue_repo import IssueRepo, IssueRow
from limo.hosts.repo import MergeRequestRepo, MrRecord
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import planned_repo
from limo.requirements.paths import plan_rel, requirements_dir, rq_dir
from limo.runner.repo import QueueRepo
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
        self,
        projects: ProjectRepo,
        tickets: TicketBoard,
        runs: RunService,
        queues: tuple[QueueRepo, MergeRequestRepo, IssueRepo, MoveRepo],
    ) -> None:
        self._projects = projects
        self._mrs = queues[1]
        self._issues = queues[2]
        self._moves = queues[3]
        self._tickets = tickets
        self._runs = runs
        self._queue = queues[0]

    def board(self, project_name: str, requirement: str | None = None, text: str | None = None) -> Board:
        """The project's tickets; `requirement` keeps one RQ-n's, `text` those whose title, scenario
        blocks or plan contain it (case-insensitive, blank = no filter); both set → both must match."""
        project = self._project(project_name)
        workspace = Path(project.workspace)
        tickets = [t for t in self._board(project) if requirement is None or t.requirement == requirement]
        needle = (text or "").strip().casefold()
        if needle:
            blocks: dict[str, dict[str, str]] = {}
            tickets = [t for t in tickets if needle in _haystack(workspace, t, blocks)]
        queued = self._queue.list(project.id)
        return Board(
            project=project.name,
            statuses=list(TICKET_STATUSES),
            requirements=_requirements(workspace),
            tickets=tickets,
            queued=[t.id for t in tickets if t.id in queued and t.status == "todo"],
            batch=self._batch(project),
        )

    def _batch(self, project: Project) -> BatchPlan | None:
        """The batch plan run (Plan on the planning column) while it is queued or running."""
        for run in self._runs.runs_for_agent(project.id, "plan", 20):
            if run.args == BATCH and run.status in ("queued", "running"):
                return BatchPlan(run_id=run.id, status=run.status, tickets=(run.note or "").split())
        return None

    def enqueue(self, project_name: str, ticket_id: str) -> Board:
        """Queue a todo ticket for the runner to plan (dropped on Planned); it waits for its dependencies."""
        project = self._project(project_name)
        ticket = next((t for t in self._board(project) if t.id == ticket_id), None)
        if ticket is None:
            raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
        if ticket.status != "todo":
            raise Conflict(
                "ticket_not_todo", f"{ticket_id} is {ticket.status}; only a todo ticket can be queued"
            )
        self._queue.add(project.id, ticket_id)
        return self.board(project_name)

    def dequeue(self, project_name: str, ticket_id: str) -> Board:
        project = self._project(project_name)
        self._queue.remove(project.id, {ticket_id})
        return self.board(project_name)

    def ticket(self, project_name: str, ticket_id: str) -> TicketDetail:
        project = self._project(project_name)
        ticket = next((t for t in self._board(project) if t.id == ticket_id), None)
        if ticket is None:
            raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
        workspace = Path(project.workspace)
        blocks = _rq_blocks(workspace, ticket.requirement)
        plan = workspace / plan_rel(ticket.id)
        return TicketDetail(
            ticket=ticket,
            scenarios=[ScenarioText(id=sc, text=blocks[sc]) for sc in ticket.scenarios if sc in blocks],
            plan=plan.read_text() if plan.is_file() else None,
            runs=self._runs.runs_for_ticket(project.id, ticket.id),
            moves=self._moves.for_ticket(project.name, ticket.id),
        )

    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _board(self, project: Project) -> list[BoardTicket]:
        rows = json.loads(self._tickets.board_json(Path(project.workspace), project.name))
        mrs = self._mrs.latest_by_ticket(project.id)
        issues = self._issues.for_project(project.id)
        moves = self._moves.latest_by_ticket(project.name)
        kind = "MR" if project.host == "gitlab" else "PR"
        workspace = Path(project.workspace)
        return [
            BoardTicket(
                **row,
                mr=_mr(mrs.get(row["id"]), kind),
                issue=_issue(issues.get(row["id"])),
                moved=moves.get(row["id"]),
                repo=planned_repo(workspace, row["id"]),
            )
            for row in rows
        ]


def _rq_number(name: str) -> tuple[int, str]:
    digits = name.removeprefix("RQ-")
    return (int(digits), name) if digits.isdigit() else (1 << 30, name)


def _requirements(workspace: Path) -> list[str]:
    """Every requirement document with a map, in RQ number order."""
    return sorted((p.parent.name for p in requirements_dir(workspace).glob("*/map.yaml")), key=_rq_number)


def _rq_blocks(workspace: Path, requirement: str) -> dict[str, str]:
    blocks: dict[str, str] = {}
    for feature in sorted((rq_dir(workspace, requirement) / "scenarios").glob("*.feature")):
        blocks.update(scenario_blocks(feature.read_text(errors="ignore")))
    return blocks


def _haystack(workspace: Path, ticket: BoardTicket, cache: dict[str, dict[str, str]]) -> str:
    """Casefolded title + the ticket's scenario blocks + its plan."""
    if ticket.requirement not in cache:
        cache[ticket.requirement] = _rq_blocks(workspace, ticket.requirement)
    blocks = cache[ticket.requirement]
    plan = workspace / plan_rel(ticket.id)
    parts = [ticket.title, *(blocks.get(sc, "") for sc in ticket.scenarios)]
    parts.append(plan.read_text(errors="ignore") if plan.is_file() else "")
    return "\n".join(parts).casefold()


def _issue(row: IssueRow | None) -> TicketIssue | None:
    return None if row is None else TicketIssue(number=row.number, url=row.url)


def _mr(record: MrRecord | None, kind: str) -> TicketMr | None:
    if record is None:
        return None
    return TicketMr(number=record.number, url=record.url, state=record.state, kind=kind)
