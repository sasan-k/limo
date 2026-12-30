import json
from pathlib import Path
from typing import Literal

from limo.agents.build_model import BuildModel, BuildModels
from limo.agents.plan_context import BATCH
from limo.agents.service import RunService
from limo.board.models import (
    BatchPlan,
    Board,
    BoardTicket,
    MrLogEntry,
    ScenarioText,
    TicketDetail,
    TicketDocs,
    TicketIssue,
    TicketMr,
)
from limo.board.moves import MoveRepo
from limo.common.constants import TICKET_STATUSES
from limo.common.errors import Conflict, NotFound
from limo.hosts.issue_repo import IssueRepo, IssueRow
from limo.hosts.repo import MergeRequestRepo, MrRecord
from limo.incidents.digest import review_rounds
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import planned_repo
from limo.requirements.paths import plan_rel, requirements_dir
from limo.requirements.ticket_doc import TicketMeta, rq_blocks, ticket_brief, ticket_spec
from limo.runner.repo import QueueRepo, StartedRepo
from limo.runner.tickets import TicketBoard


class BoardService:
    def __init__(
        self,
        projects: ProjectRepo,
        tickets: TicketBoard,
        runs: RunService,
        queues: tuple[QueueRepo, MergeRequestRepo, IssueRepo, MoveRepo, StartedRepo],
        extras: tuple[BuildModels | None, int] = (None, 0),
    ) -> None:
        """`extras`: the build model picker, and the review round limit (0: none)."""
        self._build_models, self._review_round_limit = extras
        self._projects = projects
        self._mrs = queues[1]
        self._issues = queues[2]
        self._moves = queues[3]
        self._tickets = tickets
        self._runs = runs
        self._queue = queues[0]
        self._started = queues[4]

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
        in_queue = self._queue.list(project.id)
        queued = [t.id for t in tickets if t.id in in_queue and t.status == "todo"]
        return Board(
            project=project.name,
            statuses=list(TICKET_STATUSES),
            requirements=_requirements(workspace),
            tickets=tickets,
            queued=queued,
            revisions=[t for t in queued if (workspace / plan_rel(t)).is_file()],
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

    def ticket(self, project_name: str, ticket_id: str, docs: bool = True) -> TicketDetail:
        """One ticket's details; an archived requirement's too (read, for review). `docs` False leaves out
        the spec, scenarios and plan (the details page loads them with `docs` when they are opened)."""
        project = self._project(project_name)
        tickets = self._board(project, "all")
        ticket = _find(tickets, ticket_id)
        done = {t.id for t in tickets if t.status == "done"}
        workspace = Path(project.workspace)
        texts = self._docs(project, ticket) if docs else TicketDocs(scenarios=[], plan=None)
        runs = self._runs.runs_for_ticket(project.id, ticket.id)
        moves = self._moves.for_ticket(project.name, ticket.id)
        first = min([r.created_at for r in runs] + [m.at for m in moves], default=None)
        mrs = self._mrs.all_for_ticket(project.id, ticket.id)
        watched = mrs[-1] if mrs and mrs[-1].state == "open" and mrs[-1].watch else None
        return TicketDetail(
            resolver_watch=watched.watch if watched else "",
            resolver_watch_at=watched.watch_at if watched else None,
            ticket=ticket,
            brief=ticket_brief(workspace, _meta(ticket)),
            spec=texts.spec,
            scenarios=texts.scenarios,
            plan=texts.plan,
            runs=runs,
            shared_runs=self._runs.batch_plans_of(project.id, ticket.id),
            other_spend=self._runs.ticket_extra_spend(project.id, ticket.id),
            moves=moves,
            ticketed_at=self._runs.ticketed_at(project.id, ticket.requirement, first),
            merge_log=[MrLogEntry(**vars(line)) for line in self._mrs.log_for_ticket(project.id, ticket.id)],
            started=ticket.id in self._started.list(project.id),
            replan=ticket.status == "todo" and (workspace / plan_rel(ticket.id)).is_file(),
            waiting_on=[d for d in ticket.depends_on if d not in done and d != ticket.part_of],
            build_model=self._build_models.resolve(project, ticket.id) if self._build_models else None,
            review_rounds=len(review_rounds(workspace, ticket.id)),
            review_round_limit=self._review_round_limit,
        )

    def docs(self, project_name: str, ticket_id: str) -> TicketDocs:
        """A ticket's spec, scenarios' Gherkin and plan."""
        project = self._project(project_name)
        return self._docs(project, _find(self._board(project, "all"), ticket_id))

    def _docs(self, project: Project, ticket: BoardTicket) -> TicketDocs:
        workspace = Path(project.workspace)
        blocks = rq_blocks(workspace, ticket.requirement)
        plan = workspace / plan_rel(ticket.id)
        issues = {t: row.number for t, row in self._issues.for_project(project.id).items()}
        return TicketDocs(
            spec=ticket_spec(workspace, _meta(ticket), issues),
            scenarios=[ScenarioText(id=sc, text=blocks[sc]) for sc in ticket.scenarios if sc in blocks],
            plan=plan.read_text() if plan.is_file() else None,
        )

    def set_build_model(self, project_name: str, ticket_id: str, model: str | None) -> BuildModel:
        """A human's build model for the ticket's next build runs; None returns to the plan's pick."""
        project = self._project(project_name)
        if self._build_models is None or not any(t.id == ticket_id for t in self._board(project)):
            raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
        return self._build_models.set(project, ticket_id, model)

    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _board(self, project: Project, archived: Literal["", "all"] = "") -> list[BoardTicket]:
        rows = json.loads(self._tickets.board_json(Path(project.workspace), project.name, archived))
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


def _find(tickets: list[BoardTicket], ticket_id: str) -> BoardTicket:
    ticket = next((t for t in tickets if t.id == ticket_id), None)
    if ticket is None:
        raise NotFound("ticket_not_found", f"ticket {ticket_id} not found")
    return ticket


def _meta(ticket: BoardTicket) -> TicketMeta:
    return TicketMeta(
        ticket.id,
        ticket.title,
        ticket.requirement,
        tuple(ticket.scope),
        tuple(ticket.scenarios),
        tuple(ticket.depends_on),
    )


def _rq_number(name: str) -> tuple[int, str]:
    digits = name.removeprefix("RQ-")
    return (int(digits), name) if digits.isdigit() else (1 << 30, name)


def _requirements(workspace: Path) -> list[str]:
    """Every requirement document with a map, in RQ number order."""
    return sorted((p.parent.name for p in requirements_dir(workspace).glob("*/map.yaml")), key=_rq_number)


def _haystack(workspace: Path, ticket: BoardTicket, cache: dict[str, dict[str, str]]) -> str:
    """Casefolded title + the ticket's scenario blocks + its plan."""
    if ticket.requirement not in cache:
        cache[ticket.requirement] = rq_blocks(workspace, ticket.requirement)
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
    return TicketMr(
        number=record.number,
        url=record.url,
        state=record.state,
        kind=kind,
        approved=record.approved,
        auto_merge=record.auto_merge,
        auto_merge_error=record.auto_merge_error,
    )
