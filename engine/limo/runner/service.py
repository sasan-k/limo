import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from limo.agents.models import RunIn
from limo.agents.service import RunService
from limo.common.errors import ExternalError, NotFound, Unprocessable
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.issues import IssueService
from limo.inbox.models import InboxItem
from limo.inbox.service import InboxService
from limo.incidents.models import Incident
from limo.incidents.service import IncidentService
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.service import RequirementService
from limo.runner.models import PollResult, StepResult
from limo.runner.repo import NextTicketRepo
from limo.runner.shipping import ShippingService, ticket_branch
from limo.runner.tickets import TicketBoard, TicketState
from limo.vcs.git import GitError, GitOps

AgentName = Literal["plan", "build", "verify", "close"]
NEXT_AGENT: dict[str, AgentName] = {"verified": "close", "built": "verify", "planned": "build"}


@dataclass(frozen=True)
class RunnerDeps:
    runs: RunService
    projects: ProjectRepo
    board: TicketBoard
    inbox: InboxService
    shipping: ShippingService
    git: GitOps
    issues: IssueService
    incidents: IncidentService
    issue_repo: IssueRepo
    requirements: RequirementService
    picks: NextTicketRepo


class RunnerService:
    def __init__(self, deps: RunnerDeps, max_concurrent: int, lock: "threading.RLock | None" = None) -> None:
        self._runs = deps.runs
        self._projects = deps.projects
        self._board = deps.board
        self._inbox = deps.inbox
        self._shipping = deps.shipping
        self._git = deps.git
        self._issues = deps.issues
        self._incidents = deps.incidents
        self._issue_repo = deps.issue_repo
        self._requirements = deps.requirements
        self._picks = deps.picks
        self._max_concurrent = max_concurrent
        self._lock = lock or threading.RLock()  # shared with architecture runs (one workspace checkout)

    def step(self, project_name: str) -> StepResult:
        """One runner step over the project's board; serialized so the runner loop and HTTP callers never
        dispatch twice. Never starts architecture or spec: those run only from their buttons."""
        with self._lock:
            return self._step(project_name)

    def _step(self, project_name: str) -> StepResult:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        self._incidents.sweep_timeouts(project)
        if self._runs.active_count() >= self._max_concurrent:
            return StepResult(run=None, reason="run_active")
        states, ready = self._board.read(Path(project.workspace), project.name)
        self._issues.sync(project, states)
        outcome = self._incidents.handle(project, states)
        if outcome is not None:
            return outcome
        pick = self._current_pick(project, states)
        held = set(self._inbox.held_tickets(project.id))
        held |= self._incidents.open_tickets(project.id)
        states = [s for s in states if s.id not in held]
        ready = [t for t in ready if t not in held]
        if self._ship_pending(project, states):
            return StepResult(run=None, reason="shipped")
        target: tuple[AgentName, str, str] | None = next(
            ((NEXT_AGENT[s.status], s.id, s.status) for s in states if s.status in NEXT_AGENT), None
        )
        if target is None and ready:
            target = ("plan", pick if pick in ready else ready[0], "todo")
        if target is None:
            return StepResult(run=None, reason="no_ready_ticket")
        agent, ticket, ticket_status = target
        self._start_branch(project, ticket)
        note = self._incidents.consume_note(project.id, ticket) if agent == "plan" else None
        run = self._runs.start(
            project.name, RunIn(agent=agent, ticket=ticket, ticket_status=ticket_status, note=note)
        )
        return StepResult(run=run, reason="started")

    def continue_hold(self, hold_id: str) -> StepResult:
        hold = self._inbox.take(hold_id)
        return self.step(hold.project)

    def inbox(self) -> list[InboxItem]:
        items = [InboxItem(**hold.model_dump(), link=None) for hold in self._inbox.list()]
        items += self._requirements.inbox_questions()
        for e in self._incidents.escalations():
            project = self._projects.get_by_name(e.project)
            issue = None
            if project is not None:
                issue = self._issue_repo.for_project(project.id).get(e.row.ticket)
            items.append(
                InboxItem(
                    id=e.row.id,
                    project=e.project,
                    ticket=e.row.ticket,
                    kind="escalation",
                    reason=e.row.ask or "needs a human",
                    created_at=e.created_at,
                    link=None if issue is None else issue.url,
                )
            )
        return sorted(items, key=lambda item: item.created_at)

    def continue_item(self, item_id: str, response: str | None) -> StepResult:
        if self._requirements.is_question_item(item_id):
            if response is None:
                raise Unprocessable("response_required", "a question needs an answer")
            return StepResult(run=self._requirements.answer_item(item_id, response), reason="answered")
        if self._inbox.has(item_id):
            return self.continue_hold(item_id)
        if not self._incidents.exists(item_id):
            raise NotFound("hold_not_found", f"item {item_id} not found")
        if response is None:
            raise Unprocessable("response_required", "an escalation needs a response")
        name = self._incidents.answer(item_id, response)
        return self.step(name)

    def poll(self, project_name: str) -> PollResult:
        with self._lock:
            return self._poll(project_name)

    def _poll(self, project_name: str) -> PollResult:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        result = self._shipping.poll(project)
        self._incidents.collect_replies(project)
        return result

    def incidents(self, project_name: str) -> list[Incident]:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        return self._incidents.list(project)

    def _ship_pending(self, project: Project, states: list[TicketState]) -> bool:
        for state in states:
            if state.status == "review" and self._shipping.needs_ship(project.id, state.id):
                self._shipping.ship(project, state.id)
                return True
        return False

    def _current_pick(self, project: Project, states: list[TicketState]) -> str | None:
        """The ticket picked to plan next; a pick whose ticket has left todo is used up and cleared."""
        pick = self._picks.get(project.id)
        if pick is not None and any(s.id == pick and s.status != "todo" for s in states):
            self._picks.clear(project.id)
            return None
        return pick

    def _start_branch(self, project: Project, ticket: str) -> None:
        try:
            self._git.start_ticket(Path(project.workspace), ticket_branch(ticket), project.default_branch)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
