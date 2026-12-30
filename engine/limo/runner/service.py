import json
import logging
import re
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from limo.agents.context_pack import doc_files
from limo.agents.models import NOTE_LIMIT, Run, RunIn
from limo.agents.plan_context import BATCH
from limo.agents.service import RunService
from limo.approvals.models import STAGE_INPUT
from limo.approvals.service import ApprovalService
from limo.artifacts.service import ArtifactReviews
from limo.checks.service import CheckService
from limo.common.errors import Conflict, ExternalError, NotFound, Unprocessable
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.issues import IssueService, IssueSync
from limo.hosts.repo import MrRecord
from limo.inbox.models import InboxItem
from limo.inbox.service import InboxService
from limo.incidents.models import Incident
from limo.incidents.service import IncidentService, Stage
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.requirements.paths import plan_rel, reports_dir
from limo.requirements.service import RequirementService
from limo.runner.models import PollResult, StepResult
from limo.runner.replan import PlanWait, active, limiting, wait_text
from limo.runner.repo import QueueRepo, StartedRepo
from limo.runner.shipping import PollFailed, ShippingService, latest_review
from limo.runner.tickets import TicketBoard, TicketRef, TicketState
from limo.vcs.git import GitError
from limo.vcs.views import PlanViews
from limo.vcs.worktrees import TicketWorkspaces

AgentName = Literal["plan", "build", "verify", "close", "qa", "docs"]
CHECKS: dict[str, AgentName] = {"qa": "qa", "docs": "docs"}  # before the push (limo.checks)
NEXT_AGENT: dict[str, AgentName] = {"verified": "close", "built": "verify", "planned": "build", **CHECKS}
# Without the Verify stage a built ticket ships (its MR opens); review comments come back to Build
NO_VERIFY: dict[str, AgentName] = {"verified": "close", "planned": "build", **CHECKS}
FINISHED = frozenset({"done", "abandoned"})
QA_ASK = "QA tried the change: look at the proof, then approve it for its MR or send it back"
Target = tuple[AgentName, str, str]


def _deps_done(state: TicketState, done: set[str]) -> bool:
    """Every ticket it depends on is done; a part builds alongside the ticket it is part of."""
    return all(dep in done or dep == state.part_of for dep in state.depends_on)


def waiting_on(state: TicketState, states: list[TicketState]) -> list[str]:
    """The tickets it depends on that are not done yet (the ticket it is a part of never counts)."""
    done = {s.id for s in states if s.status == "done"}
    return [dep for dep in state.depends_on if dep not in done and dep != state.part_of]


@dataclass(frozen=True)
class RunnerDeps:
    runs: RunService
    projects: ProjectRepo
    board: TicketBoard
    inbox: InboxService
    shipping: ShippingService
    issues: IssueService
    incidents: IncidentService
    issue_repo: IssueRepo
    requirements: RequirementService
    queue: QueueRepo
    worktrees: TicketWorkspaces
    approvals: ApprovalService
    views: PlanViews
    repos: ProjectRepos
    reviews: ArtifactReviews
    started: StartedRepo
    checks: CheckService
    wait_for_requirement_merge: bool = False  # tickets wait for their RQ MR to merge
    verify_stage: bool = False  # Verify + Close after Build; off: Build → MR


class RunnerService:
    def __init__(
        self,
        deps: RunnerDeps,
        limits: tuple[int, int],
        lock: "threading.RLock | None" = None,
    ) -> None:
        """`limits` = (agent runs at a time across projects, active tickets per project)."""
        self._runs = deps.runs
        self._projects = deps.projects
        self._board = deps.board
        self._inbox = deps.inbox
        self._shipping = deps.shipping
        self._issues = deps.issues
        self._incidents = deps.incidents
        self._issue_repo = deps.issue_repo
        self._requirements = deps.requirements
        self._queue = deps.queue
        self._worktrees = deps.worktrees
        self._approvals = deps.approvals
        self._views = deps.views
        self._repos = deps.repos
        self._reviews = deps.reviews
        self._started = deps.started
        self._checks = deps.checks
        self._wait_for_merge = deps.wait_for_requirement_merge
        self._verify = deps.verify_stage
        self._next = NEXT_AGENT if deps.verify_stage else NO_VERIFY
        self._max_concurrent, self._max_active = limits
        self._lock = lock or threading.RLock()  # shared with architecture runs (one workspace checkout)

    def step(self, project_name: str) -> StepResult:
        """One runner step over the project's board; serialized so the runner loop and HTTP callers never
        dispatch twice. Never starts architecture or spec: those run only from their buttons."""
        with self._lock:
            return self._step(project_name)

    def settle(self, project_name: str) -> StepResult | None:
        """Apply a finished resolver run's action without stepping the board: runs while the runner is off,
        so a resolver started by inbox Continue still escalates or resolves. Starts no run."""
        with self._lock:
            project = self._projects.get_by_name(project_name)
            if project is None:
                return None
            self._close_finished(project)
            return self._incidents.apply_finished(project)

    def _close_finished(self, project: Project) -> None:
        """A merge (or a cancel) ends the ticket: what still waited on it (a hold, an escalation, an
        approval, a fix pass's to-do) is closed, so nothing acts on it later. Before resolver actions are
        applied: one that ends after the merge must not move the ticket."""
        finished = self._board.finished(project.name)
        if finished:
            self._inbox.close_for(project.id, finished)
            self._approvals.close_for(project.id, finished)
            self._reviews.close_for(project.id, finished)
            self._incidents.close_finished(project.id, finished)

    def _deliver_queued(self, project: Project) -> None:
        """Feedback typed while a ticket's run was under way goes to Build once that run has ended."""
        for ticket in self._shipping.deliver_queued(project, self._runs.active_tickets(project.id)):
            self._incidents.close_for_ticket(project.id, ticket, "feedback sent to Build")

    def _step(self, project_name: str) -> StepResult:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        self._incidents.sweep_timeouts(project)
        self._close_finished(project)
        self._deliver_queued(project)
        if self._runs.active_count() >= self._max_concurrent:
            return StepResult(run=None, reason="run_active")
        states, ready = self._board.read(Path(project.workspace), project.name)
        self._issues.sync(project, states, self._planning(project))
        exempt = self._fix_not_tried(project) | self._shipping.retrying(project.id)
        outcome = self._incidents.handle(project, states, exempt)
        if outcome is not None:
            return outcome
        queued = self._current_queue(project, states)
        busy = self._runs.active_tickets(project.id)
        started = self._current_started(project, states)
        groups = {s.group for s in states if active(s) or s.id in busy}
        counted = limiting(states, busy, started)
        held = set(self._inbox.held_tickets(project.id))
        held |= self._incidents.open_tickets(project.id)
        held |= self._shipping.retrying(project.id)  # its failed jobs run again: no other build meanwhile
        states = [s for s in states if s.id not in held and s.id not in busy]
        ready = [t for t in ready if t not in held and t not in busy and t in queued]
        waiting = self._waiting_on_review(project)
        if ready and not [t for t in ready if t not in waiting]:
            ready, unmerged = [], True
        else:
            ready, unmerged = [t for t in ready if t not in waiting], False
        rerun = self._approvals.take_rerun(project, held)
        if rerun is not None:
            status = STAGE_INPUT[rerun.stage]
            data = RunIn(agent=rerun.stage, ticket=rerun.ticket, ticket_status=status, note=rerun.note)
            return self._dispatch(project, data)
        if self._ship_pending(project, states):
            return StepResult(run=None, reason="shipped")
        batching = self._batching(project)  # a plan the batch wrote, ticket not set planned yet: no re-plan
        has_plan = {t for t in ready if (Path(project.workspace) / plan_rel(t)).is_file()}
        planned = has_plan - batching
        if self._runs.agent_active("qa"):  # one at a time: QA starts apps, and their ports would clash
            states = [s for s in states if s.status != "qa"]
        target = self._target(states, [t for t in ready if t in planned], (groups, started, counted))
        if isinstance(target, str):
            guide = self._requirements.guide_due(project)
            if guide is not None:  # a done requirement's production check guide, when nothing else runs
                run = self._runs.start(project.name, RunIn(agent="guide", requirement=guide))
                return StepResult(run=run, reason="started")
            reason = "requirement_unmerged" if target == "no_ready_ticket" and unmerged else target
            return StepResult(run=None, reason=reason)
        agent, ticket, ticket_status = target
        note = self._incidents.consume_note(project, ticket, agent) if agent in ("plan", "build") else None
        data = RunIn(agent=agent, ticket=ticket, ticket_status=ticket_status, note=note)
        return self._dispatch(project, self._with_fix(project, ticket, data) if agent == "build" else data)

    def _with_fix(self, project: Project, ticket: str, data: RunIn) -> RunIn:
        """A build that fixes what was found (MR review comments, or QA before the push): a fix pass on the
        same branch, no reset. New MR comments come first, with QA's findings; what QA finds in that pass is
        fixed as `qa=<round>`, so the review answers already written stay."""
        review, found = self._shipping.review_fix(project, ticket), self._checks.fix(project, ticket)
        if (
            review is not None
            and found is not None
            and self._runs.ran(project.id, "build", _review(review), ticket)
        ):
            review = None
        if review is not None:
            args, texts = _review(review), [data.note, review[1], found and found[1]]
        elif found is not None:
            args, texts = f"qa={found[0]}", [data.note, found[1]]
        else:
            return data
        note = "\n".join(t for t in texts if t)
        return data.model_copy(update={"args": args, "note": note[:NOTE_LIMIT]})

    def _fix_not_tried(self, project: Project) -> frozenset[str]:
        """Tickets a review sent back to Build whose fix pass for the newest review has not run yet: their
        last (build) run is not a stuck sign. Once that fix pass ran and left the ticket planned, it is stuck
        as any build."""
        due = self._shipping.fix_due(project.id)
        out: set[str] = set()
        for t in due:
            run = self._runs.latest_for_ticket(project.id, t)
            fix = self._shipping.review_fix(project, t)
            if run is not None and fix is not None and self._runs.ran(project.id, "build", _review(fix), t):
                if run.agent in CHECKS or (run.args or "").startswith("qa="):
                    continue  # past the fix pass, in its checks: stuck as any run
            if run is None or fix is None or run.args != _review(fix):
                out.add(t)
        return frozenset(out)

    def _waiting_on_review(self, project: Project) -> set[str]:
        """Tickets whose requirement document's files are not merged yet: they are not planned until then
        (only with LIMO_WAIT_FOR_REQUIREMENT_MERGE; off by default)."""
        if not self._wait_for_merge:
            return set()
        unmerged = self._reviews.unmerged_requirements(project)
        if not unmerged:
            return set()
        tickets = json.loads(self._board.board_json(Path(project.workspace), project.name))
        return {str(t["id"]) for t in tickets if t.get("requirement") in unmerged}

    def _dispatch(self, project: Project, data: RunIn) -> StepResult:
        """Check out the ticket branch (fresh for a full rebuild) and start the stage run; a plan of a
        multi-repo project gets its view of every repo instead."""
        ticket = data.ticket or ""
        if data.agent == "qa":
            data = data.model_copy(update={"args": f"round={self._checks.begin_qa(project, ticket)}"})
        elif data.agent == "docs":
            self._checks.begin_docs(project, ticket)
        elif data.agent == "plan":
            self._checks.drop_fix(project, ticket)  # the new plan is built whole
        if data.agent == "plan" and self._repos.multi(project):
            self._prepare_view(project, ticket)
        else:
            fresh = data.agent == "build" and data.args is None and full_rebuild(project, ticket)
            self._start_branch(project, ticket, fresh=fresh, keep_conflicts=data.agent == "build")
            data = self._with_freshness(project, data)
        return StepResult(run=self._runs.start(project.name, data), reason="started")

    def _with_freshness(self, project: Project, data: RunIn) -> RunIn:
        """A stage other than Build on a branch still behind the default branch (the merge conflicted, so it
        was left for Build): its note says so, so it does not plan or judge against code that is not there
        yet. Build starts with the conflicting merge in progress instead."""
        if data.agent == "build" or data.ticket is None:
            return data
        line = self._worktrees.freshness(project, data.ticket)
        if line is None or " behind " not in line:
            return data
        note = f"{data.note}\n{line}" if data.note else line
        return data.model_copy(update={"note": note[:NOTE_LIMIT]})

    def plan_batch(self, project_name: str) -> Run:
        """Plan on the Board: one plan run writes the first plan of every queued ticket still in todo (in
        board order). It works in a view of every repo on the default branch and writes only work/."""
        with self._lock:
            project = self._projects.get_by_name(project_name)
            if project is None:
                raise NotFound("project_not_found", f"project {project_name} not found")
            recent = self._runs.runs_for_agent(project.id, "plan", 20)
            if any(r.args == BATCH and r.status in ("queued", "running") for r in recent):
                raise Conflict("plan_running", "a plan run is already planning this project's tickets")
            states, _ = self._board.read(Path(project.workspace), project.name)
            queued = self._current_queue(project, states)
            workspace = Path(project.workspace)
            tickets = [
                s.id
                for s in states
                if s.id in queued and s.status == "todo" and not (workspace / plan_rel(s.id)).is_file()
            ]
            if not tickets:
                raise Conflict("nothing_to_plan", "no ticket without a plan in the planning column")
            try:
                self._worktrees.refresh_repos(project)  # plans read the clones: latest default branch
                self._views.prepare(project, BATCH)
            except OSError as e:
                raise ExternalError("view_failed", f"could not prepare the plan view: {e}") from e
            return self._runs.start(project.name, RunIn(agent="plan", args=BATCH, note=" ".join(tickets)))

    def _batching(self, project: Project) -> set[str]:
        """Tickets a queued or running batch plan covers (named in its note). The batch writes each plan
        before it sets the ticket planned: in between, a todo ticket with a plan is not a re-plan."""
        return {
            t
            for r in self._runs.runs_for_agent(project.id, "plan", 20)
            if r.args == BATCH and r.status in ("queued", "running")
            for t in (r.note or "").split()
        }

    def _planning(self, project: Project) -> frozenset[str]:
        """Tickets whose planning has started: a plan run of them is under way (a batch names them in its
        note) or their plan is written. Only these (and tickets past todo) get anything on the repo host."""
        busy = {
            t
            for r in self._runs.runs_for_agent(project.id, "plan", 20)
            if r.status in ("queued", "running")
            for t in ([r.ticket] if r.ticket else (r.note or "").split())
        }
        plans = Path(project.workspace) / "work" / "plans"
        written = {p.stem for p in plans.glob("TKT-*.md")} if plans.is_dir() else set()
        return frozenset(busy | written)

    def _prepare_view(self, project: Project, ticket: str) -> None:
        """The plan view over every repo, each clone first brought up to its default branch; a ticket that
        already has a worktree catches up with its repo's default branch."""
        try:
            self._worktrees.refresh_repos(project)
            if self._worktrees.path(project, ticket).is_dir():
                self._worktrees.catch_up(project, ticket)
            self._views.prepare(project, ticket)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e

    def approve(self, project_name: str, ticket: str) -> StepResult:
        """Approve a held stage (ticket → its result status), then take a runner step."""
        with self._lock:
            approval = self._approvals.approve(project_name, ticket)
            if approval.stage == "qa" and (project := self._projects.get_by_name(project_name)):
                self._checks.approved(project, ticket)
            return self._step(project_name)

    def reject(self, project_name: str, ticket: str, note: str) -> StepResult:
        """Reject a held stage: rerun it with the note on the next step, or escalate at the attempt limit. The
        QA proof: back to Build with the note, as often as the person asks."""
        with self._lock:
            if self._approvals.held_stage(project_name, ticket) == "qa":
                why = f"You sent it back after QA: {note}"
                self._checks.send_back(
                    self._approvals.release(project_name, ticket, "planned", why), ticket, note
                )
                return self._step(project_name)
            rejection = self._approvals.reject(project_name, ticket, note)
            if not rejection.escalate:
                return self._step(project_name)
            a = rejection.approval
            summary = (
                f"{ticket} was rejected after {a.stage} attempt {a.attempt} (attempt limit reached): {note}"
            )
            return self._incidents.escalate_ticket(rejection.project, ticket, a.run_id, summary)

    def rerun_qa(self, project_name: str, ticket: str) -> StepResult:
        """QA tries the same change once more, with no new build: it could not, or it proved too little."""
        with self._lock:
            if self._approvals.held_stage(project_name, ticket) != "qa":
                raise Conflict("not_awaiting_approval", f"{ticket} is not awaiting approval of its QA proof")
            status = self._checks.again(project_name, ticket)
            self._approvals.release(project_name, ticket, status, "You asked for QA again")
            return self._step(project_name)

    def continue_hold(self, hold_id: str) -> StepResult:
        hold = self._inbox.take(hold_id)
        return self.step(hold.project)

    def inbox(self) -> list[InboxItem]:
        items = [InboxItem(**hold.model_dump(), link=None) for hold in self._inbox.list()]
        items += self._requirements.inbox_questions()
        items += self._approval_items()
        items += self._reviews.todo_items()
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
                    detail=e.row.detail,
                    created_at=e.created_at,
                    link=None if issue is None else issue.url,
                    stage=self._incidents.retry_stage(e.row),
                    choices=self._incidents.choices(e.row),
                    run_id=e.row.run_id,  # the run that went wrong: its report and failed commands
                )
            )
        return sorted(self._live(items), key=lambda item: item.created_at)

    def _live(self, items: list[InboxItem]) -> list[InboxItem]:
        """Items but those of an archived requirement's tickets (they come back on restore) and of finished
        tickets, at once: the runner closes those for good on its next tick (`_close_finished`)."""
        hidden: dict[str, set[str]] = {}
        for name in {i.project for i in items if i.ticket}:
            project = self._projects.get_by_name(name)
            if project is not None:
                hidden[name] = self._board.archived(Path(project.workspace), name) | self._board.finished(
                    name
                )
        return [i for i in items if not (i.ticket and i.ticket in hidden.get(i.project, set()))]

    def _approval_items(self) -> list[InboxItem]:
        """One Inbox item per ticket awaiting approval; its id is the held run's id."""
        return [
            InboxItem(
                id=a.run_id,
                project=a.project,
                ticket=a.ticket,
                kind="approval",
                reason=QA_ASK
                if a.stage == "qa"
                else f"{a.stage} finished (attempt {a.attempt}); approve or reject",
                created_at=a.created_at,
                stage=a.stage,
                run_id=a.run_id,
            )
            for a in self._approvals.pending_all()
        ]

    def continue_item(self, item_id: str, response: str | None) -> StepResult:
        if self._requirements.is_question_item(item_id):
            if response is None:
                raise Unprocessable("response_required", "a question needs an answer")
            return StepResult(run=self._requirements.answer_item(item_id, response), reason="answered")
        if self._inbox.has(item_id):
            return self.continue_hold(item_id)
        if self._reviews.is_todo(item_id):
            self._reviews.done(item_id)
            return StepResult(run=None, reason="done")
        if not self._incidents.exists(item_id):
            raise NotFound("hold_not_found", f"item {item_id} not found")
        if response is None:
            raise Unprocessable("response_required", "an escalation needs a response")
        name = self._incidents.answer(item_id, response)
        return self.step(name)

    def retry_item(self, item_id: str, stage: Stage | None = None) -> StepResult:
        """Retry stage on an escalation: the ticket runs the chosen (default: its failed) stage again, no
        resolver."""
        return self.step(self._incidents.retry(item_id, stage))

    def add_review(self, project_name: str, ticket: str, text: str) -> StepResult:
        """Review feedback typed in Limo (when the MR's own comments are missed): Build fixes it on the same
        MR, as it does MR comments; then a runner step."""
        with self._lock:
            project = self._projects.get_by_name(project_name)
            if project is None:
                raise NotFound("project_not_found", f"project {project_name} not found")
            if ticket in self._runs.active_tickets(project.id):  # held: the first step after the run sends it
                self._shipping.queue_review(project, ticket, text)
                return StepResult(run=None, reason="queued")
            self._shipping.add_review(project, ticket, text)
            self._incidents.close_for_ticket(project.id, ticket, "feedback sent to Build")
            return self._step(project_name)

    def queued_reviews(self, project_name: str, ticket: str) -> list[str]:
        """Feedback typed in Limo held until the ticket's run under way ends."""
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        return self._shipping.queued_reviews(project, ticket)

    def ask_resolver(self, project_name: str, ticket: str, text: str) -> StepResult:
        """Ask the resolver, any time: a resolver run on the ticket with the request as human input; it
        picks the action (retry a stage, a fix pass on the MR, re-plan, answer, retitle) or asks back."""
        with self._lock:
            project = self._projects.get_by_name(project_name)
            if project is None:
                raise NotFound("project_not_found", f"project {project_name} not found")
            states, _ = self._board.read(Path(project.workspace), project.name)
            state = next((s for s in states if s.id == ticket), None)
            if state is None:
                raise NotFound("ticket_not_found", f"{ticket} not found")
            if state.status in FINISHED:
                raise Conflict("ticket_finished", f"{ticket} is {state.status}")
            if ticket in self._runs.active_tickets(project.id):
                raise Conflict("run_active", f"{ticket} has a run under way; ask once that finishes")
            return self._incidents.ask(project, state, text)

    def poll(self, project_name: str) -> PollResult:
        with self._lock:
            return self._poll(project_name)

    def _poll(self, project_name: str) -> PollResult:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        failed: PollFailed | None = None
        try:
            tried = self._shipping.fix_due(project.id) - self._fix_not_tried(project)
            busy = frozenset(self._runs.active_tickets(project.id))
            result = self._shipping.poll(project, busy, tried)
        except PollFailed as e:  # the rest still runs: one MR's host error must not hold the others
            failed, result = e, e.result
        for ticket in result.commented:  # a reviewer spoke: the fix pass runs instead of the escalation
            self._incidents.close_for_ticket(project.id, ticket, "new MR comments sent to Build")
        for ticket in result.unparked:  # green with nothing to fix: back in review, nothing is stuck
            self._incidents.close_for_ticket(project.id, ticket, "its MR's pipeline passed: back to review")
        for ticket in result.retried:  # the failed jobs run again: no resolver while they do
            self._incidents.close_for_ticket(project.id, ticket, "the failed pipeline runs again")
        for ticket in result.triage:  # new feedback: the resolver decides what it needs before any fix pass
            if ticket not in result.capped:
                self._incidents.triage(project, ticket)
        for ticket in result.capped:  # too many review rounds: a person decides
            review = latest_review(Path(project.workspace), ticket)
            self._incidents.escalate_reviews(project, ticket, review[0] - 1 if review else 0)
        self._reviews.poll(project)
        states, _ = self._board.read(Path(project.workspace), project.name)
        done = {s.id for s in states if s.status == "done"}
        self._shipping.release_auto_merge(project, {s.id for s in states if set(s.depends_on) <= done})
        if failed is not None:
            raise failed
        return result

    def sync_issues(self, project_name: str) -> IssueSync:
        """Sync issues: create or rewrite the project's issues (title, spec description, status label) now,
        without stepping the board: starts no run."""
        with self._lock:
            project = self._projects.get_by_name(project_name)
            if project is None:
                raise NotFound("project_not_found", f"project {project_name} not found")
            states, _ = self._board.read(Path(project.workspace), project.name)
            return self._issues.sync(project, states, self._planning(project))

    def incidents(self, project_name: str) -> list[Incident]:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        return self._incidents.list(project)

    def _ship_pending(self, project: Project, states: list[TicketState]) -> bool:
        """Push and open (or update) the MR of a ticket in review; without Verify a built ticket goes to
        review first."""
        done = {s.id for s in states if s.status == "done"}
        for state in states:
            merged = None if state.status in FINISHED else self._shipping.merged_mr(project.id, state.id)
            if merged is not None:
                self._finish_merged(project, state.id, merged)
                return True
            if self._checks.skip_off(project, state.id, state.status):
                return True
            if state.status == "built" and not self._verify:
                ref = TicketRef(Path(project.workspace), project.name, state.id)
                missing = self._docs_missing(project, state.id)
                if missing:  # Close applies them, checked against the code, then sets review
                    why = f"Build left its doc updates unapplied ({', '.join(missing)}): Close applies them"
                    self._board.set_status(ref, "verified", why)
                    return True
                if not self._checks.admit(project, state.id):  # QA and Docs first
                    return True
                self._board.set_status(ref, "review", "Build finished; its MR opens for review")
                state = replace(state, status="review")
                # a finished build's work always goes out, also when no fix was marked due (a resolver retry)
                if self._shipping.has_local_work(project, state.id):
                    self._shipping.mark_push(project.id, state.id)
            if state.status == "review" and self._shipping.needs_ship(project.id, state.id):
                if not self._checks.admit(project, state.id):
                    return True
                waiting = bool(set(state.depends_on) - done)
                self._shipping.ship(project, state.id, waiting=waiting)
                self._checks.pushed(project, state.id)
                return True
        return False

    def _docs_missing(self, project: Project, ticket: str) -> list[str]:
        """The `context/` files the plan's Doc updates change that the ticket's branch left untouched; none
        once a Close ran after the plan last changed (it reconciled them with the code: code wins)."""
        workspace = Path(project.workspace)
        plan = workspace / plan_rel(ticket)
        if not plan.is_file():
            return []
        closes = list(reports_dir(workspace).glob(f"{ticket}-close*.md"))
        if any(c.stat().st_mtime >= plan.stat().st_mtime for c in closes):
            return []
        try:
            return self._worktrees.untouched(project, ticket, doc_files(plan.read_text()))
        except GitError:
            return []

    def _finish_merged(self, project: Project, ticket: str, merged: MrRecord) -> None:
        """A ticket whose MR was merged is done, even when a run that went on after the merge (a fix pass)
        moved it: what that run changed ships as a follow-up MR."""
        number = self._shipping.ship_followup(project, ticket, merged)
        extra = f"; the later fixes opened follow-up MR !{number}" if number else "; nothing changed after it"
        ref = TicketRef(Path(project.workspace), project.name, ticket)
        self._board.set_status(ref, "done", f"MR !{merged.number} was merged{extra}")

    def _target(
        self, states: list[TicketState], revisions: list[str], groups: tuple[set[str], set[str], set[str]]
    ) -> "Target | Literal['no_ready_ticket', 'ticket_limit']":
        """Continue a ticket already under way (built, verified, or planned with a build tried); else build a
        planned ticket whose dependencies are done, with no active limit (only free run slots hold it); else
        re-plan a queued ticket that already has a plan (`revisions`) while under the active limit. First
        plans never start here: Plan on the Board plans the planning column in one run. `groups` = (groups
        under way, tickets a human started, groups that count toward the limit): a started ticket re-plans
        outside the limit."""
        under_way, started, counted = groups
        target: Target | None = next(
            ((self._next[s.status], s.id, s.status) for s in states if active(s) and s.status in self._next),
            None,
        )
        if target is not None:
            return target
        done = {s.id for s in states if s.status == "done"}
        builds = [s for s in states if s.status == "planned" and _deps_done(s, done)]
        if builds:  # a ready ticket builds at once; only free run slots hold it
            joining = next((s for s in builds if s.group in under_way), None)  # a part of a ticket under way
            return ("build", (joining or builds[0]).id, "planned")
        if not revisions:
            return "no_ready_ticket"
        own = next((t for t in revisions if t in started), None)
        if own is not None:
            return ("plan", own, "todo")
        if len(counted) >= self._max_active:
            return "ticket_limit"
        return ("plan", revisions[0], "todo")

    def _current_queue(self, project: Project, states: list[TicketState]) -> set[str]:
        """Queued tickets; a ticket stays queued until done or abandoned, so one sent back to todo
        (changes requested, replan) is planned again."""
        queued = self._queue.list(project.id)
        finished = {s.id for s in states if s.status in FINISHED}
        if finished & queued:
            self._queue.remove(project.id, finished & queued)
        self._remove_worktrees(project, finished)
        parts = {s.id for s in states if s.part_of is not None and s.part_of in queued}
        return (queued | parts) - finished

    def _current_started(self, project: Project, states: list[TicketState]) -> set[str]:
        """Tickets a human started building, until done or abandoned."""
        started = self._started.list(project.id)
        finished = {s.id for s in states if s.status in FINISHED}
        if finished & started:
            self._started.remove(project.id, finished & started)
        return started - finished

    def _startable(self, project_name: str, ticket: str, status: str) -> tuple[Project, list[TicketState]]:
        """A ticket a human wants to start now: it is `status` with a plan and nothing holds it. Raises with
        what does."""
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        states, _ = self._board.read(Path(project.workspace), project.name)
        state = next((s for s in states if s.id == ticket), None)
        if state is None:
            raise NotFound("ticket_not_found", f"{ticket} not found")
        if state.status != status or not (Path(project.workspace) / plan_rel(ticket)).is_file():
            if status == "todo":
                raise Conflict("nothing_to_replan", f"{ticket} is {state.status} or has no plan to redo")
            raise Conflict("ticket_not_planned", f"{ticket} is {state.status}; only a planned ticket builds")
        waiting = waiting_on(state, states)
        if waiting:
            raise Conflict("dependencies_not_done", f"{ticket} waits for {', '.join(waiting)} to be done")
        if ticket in self._runs.active_tickets(project.id) | self._batching(project):
            raise Conflict("run_active", f"{ticket} has a run under way")
        if ticket in set(self._inbox.held_tickets(project.id)) | self._incidents.open_tickets(project.id):
            raise Conflict("ticket_held", f"{ticket} waits in the Inbox; answer it there first")
        return project, states

    def start_build(self, project_name: str, ticket: str) -> StepResult:
        """Start build, by a human: a planned ticket whose dependencies are done builds now, beside the
        runner's own ticket and outside the active limit (it stays outside until done). Without a free run
        slot it starts once one frees."""
        with self._lock:
            project, _ = self._startable(project_name, ticket, "planned")
            self._started.add(project.id, ticket)
            if self._runs.active_count() >= self._max_concurrent:
                return StepResult(run=None, reason="run_active")
            note = self._incidents.consume_note(project, ticket, "build")
            data = RunIn(agent="build", ticket=ticket, ticket_status="planned", note=note)
            return self._dispatch(project, self._with_fix(project, ticket, data))

    def replan(self, project_name: str, ticket: str) -> StepResult:
        """Re-plan now, by a human: a todo ticket that has a plan is planned again, with the correction the
        resolver left for it, outside the active limit (it stays outside until done). Without a free run slot
        it starts once one frees."""
        with self._lock:
            project, _ = self._startable(project_name, ticket, "todo")
            self._queue.add(project.id, ticket)
            self._started.add(project.id, ticket)
            if self._runs.active_count() >= self._max_concurrent:
                return StepResult(run=None, reason="run_active")
            note = self._incidents.consume_note(project, ticket, "plan")
            return self._dispatch(
                project, RunIn(agent="plan", ticket=ticket, ticket_status="todo", note=note)
            )

    def plan_wait(self, project_name: str, ticket: str) -> PlanWait:
        """Why a queued ticket sent back to Plan is not planned yet (read only)."""
        try:
            project, states = self._startable(project_name, ticket, "todo")
        except Conflict as e:
            return PlanWait(text="" if e.code == "nothing_to_replan" else e.message)
        started = self._started.list(project.id)
        others = limiting(states, self._runs.active_tickets(project.id), started)
        limits = (self._max_concurrent, self._max_active)
        return PlanWait(
            text=wait_text(self._runs.active_count(), limits, set() if ticket in started else others)
        )

    def _remove_worktrees(self, project: Project, finished: set[str]) -> None:
        """A done or abandoned ticket's worktree is deleted; its branch stays. A worktree that cannot be
        removed is logged and tried again next step: it must never stop the runner for other tickets. Never
        while a run of the ticket is under way (an MR merged by hand during a fix pass): the run still works
        in it; it goes on the first step after the run ends."""
        busy = self._runs.active_tickets(project.id)
        for ticket in (set(self._worktrees.tickets(project)) & finished) - busy:
            try:
                self._worktrees.remove(project, ticket)
            except (GitError, OSError) as e:
                logging.getLogger(__name__).warning("could not remove %s's worktree: %s", ticket, e)

    def _start_branch(
        self, project: Project, ticket: str, fresh: bool = False, keep_conflicts: bool = False
    ) -> None:
        """The ticket's own worktree (created on its first stage); `fresh` drops earlier tries' code first.
        Every stage starts on the latest default branch: a stage on an old branch reads stale code and
        conflicts at merge. Build (`keep_conflicts`) starts with a conflicting merge in progress, its markers
        in the files, to resolve first; other stages abort it (the MR's check sends it to Build)."""
        try:
            self._worktrees.ensure(project, ticket)
            if fresh:
                self._worktrees.reset(project, ticket)
            self._worktrees.catch_up(project, ticket, keep_conflicts)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e


def _review(fix: tuple[int, str]) -> str:
    return f"review={fix[0]}"


RUN_LINE = re.compile(r"^run:\s*(\S+)", re.M)


def full_rebuild(project: Project, ticket: str) -> bool:
    """The ticket's plan asks Build to run every step (`run: all`), so it must start from clean code:
    a resumed run (`from-STEP-n`, `fix-k`) builds on what earlier tries left."""
    plan = Path(project.workspace) / plan_rel(ticket)
    found = RUN_LINE.search(plan.read_text()) if plan.is_file() else None
    return found is not None and found.group(1) == "all"
