import json
import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from limo.agents.activity import RunActivity
from limo.agents.architecture_context import (
    architecture_preloads,
    architecture_scope,
    architecture_task,
    run_mode,
    run_repo,
)
from limo.agents.auditor_context import auditor_preloads, auditor_scope, auditor_task
from limo.agents.build_model import BuildModels
from limo.agents.build_windows import Window, plan_steps, progress_rel, window_passed, windows
from limo.agents.cli_runner import CliRunner
from limo.agents.context_pack import doc_files, parse_context_pack, step_files
from limo.agents.guide_context import guide_preloads, guide_scope, guide_task
from limo.agents.models import (
    PlanStep,
    Run,
    RunActivityView,
    RunGit,
    RunIn,
    StepState,
    ToolCall,
    call_summary,
)
from limo.agents.plan_context import BATCH, batch_preloads, batch_task, plan_preloads, view_task
from limo.agents.ports import StageGate
from limo.agents.preload import Preload, preload_task
from limo.agents.proof_context import QA_DIR, docs_scope, proof_preloads, qa_rel, qa_scope
from limo.agents.read_only import read_only_look
from limo.agents.repo import RunRepo
from limo.agents.review_context import review_preloads
from limo.agents.settings_repo import AgentSettingsRepo
from limo.agents.spec_context import spec_preloads, spec_scope, spec_task
from limo.agents.tools import AccessScope, ToolBox, ToolContext, ToolOutcome
from limo.agents.troubleshoot_context import (
    args_ticket,
    troubleshoot_preloads,
    troubleshoot_scope,
    troubleshoot_task,
    view_path,
)
from limo.audit.recorder import AuditSession, ContextAudit
from limo.budget.service import BudgetService
from limo.common.errors import NotFound, Unprocessable
from limo.cost.models import TicketSpend
from limo.cost.service import CallRef, CostService
from limo.events.bus import EventBus
from limo.inbox.repo import NewHold
from limo.inbox.service import InboxService
from limo.llm.ports import LlmClient, LlmError, LlmRequest, LlmUsage
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.requirements.paths import plan_rel
from limo.vcs.git import GitError, GitOps
from limo.vcs.views import VIEW_MARKER
from limo.vcs.worktrees import LINKED, architecture_workspace, stage_workspace

# Runs after a run of that agent succeeded; returns an error that fails the run, or None.
AfterRun = Callable[[Run], str | None]


FIX_ARGS = ("review=", "qa=")  # a build run that fixes what reviewers or QA found, not the plan's steps
# A multi-repo plan reads every repo through its view but writes only plans, map splits and ADRs under work/.
# the resolver looks at everything (no secrets) and changes nothing itself: its action does
RESOLVER_SCOPE = AccessScope(
    read=None, write=(), commands=("git", "fx"), hide_secrets=True, command_rule=read_only_look
)
FIXED_SCOPES = {"resolver": RESOLVER_SCOPE}
PLAN_VIEW_SCOPE = AccessScope(read=None, write=("work/",), commands=None)


def view_repos(workspace: Path) -> list[str] | None:
    """The repo names of a plan view (its links other than work/), or None outside a view."""
    if not (workspace / VIEW_MARKER).is_file():
        return None
    return sorted(p.name for p in workspace.iterdir() if p.is_symlink() and p.name != "work")


# `claude --max-budget-usd` takes cents and rejects 0.00: with under a cent left no session can start,
# so the ticket is held for budget like a spent one (a $0.004 leftover crashed the CLI's option parsing).
log = logging.getLogger(__name__)
GIT_FILES = 50  # uncommitted paths kept per run (the count is the whole number)
MIN_CLI_BUDGET_USD = 0.01
# The CLI's result subtype when a session stops on `--max-budget-usd`.
CLI_BUDGET_SPENT = "error_max_budget_usd"


def _left(budget: float) -> str:
    return f"budget reached: ${budget:.4f} left, under the ${MIN_CLI_BUDGET_USD:.2f} a session needs"


def _payload(run: Run) -> dict[str, object]:
    return {"run_id": run.id, "agent": run.agent, "requirement": run.requirement, "ticket": run.ticket}


def _task(run: Run) -> str:
    """The run's task message: ticket, args and the replan note."""
    words = [w for w in (f"ticket={run.ticket}" if run.ticket else "", run.args or "") if w]
    task = " ".join(words) or f"agent={run.agent}"
    if run.note:
        task += f"\nnote: {run.note}"
    return task


def _assistant_event(turn: int, content: list[dict[str, Any]], usage: LlmUsage) -> dict[str, Any]:
    """An API-backend turn in the CLI's stream-json shape, so one analysis reads both."""
    raw = {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read_input_tokens": usage.cache_read_tokens,
        "cache_creation_input_tokens": usage.cache_write_tokens,
    }
    message = {"id": f"turn-{turn}", "content": content, "usage": raw}
    return {"type": "assistant", "message": message, "timestamp": datetime.now(UTC).isoformat()}


# a tool call the model wrote out as text (markup or JSON) instead of making it: nothing ran
_WRITTEN_CALL = re.compile(
    r"<\s*(?:\w+:)?(?:function_calls|invoke|tool_call|tool_use)\b|\"type\"\s*:\s*\"tool_use\""
)
WRITTEN_CALL_NUDGES = 2
WRITTEN_CALL_NUDGE = (
    "Your last message wrote a tool call out as text, so nothing ran. Make the call as a real tool use"
    " and go on with the task."
)
WRITTEN_CALL_ERROR = "it ended by writing a tool call as text instead of making it, so that call never ran"


def _billed_ticket(run: Run) -> str | None:
    """The ticket a run with no ticket is charged to: a token audit of one ticket (`audit=tkt-n`). Its
    budget is not checked against the ticket's (the audit is not the ticket's work), but its cost counts."""
    args = run.args or ""
    if run.ticket is None and run.agent == "auditor" and args.startswith("audit=tkt-"):
        return args.removeprefix("audit=").upper()
    if run.ticket is None and run.agent == "troubleshooter":
        return args_ticket(args)
    return None


def written_call(text: str | None) -> bool:
    """The text holds a tool call written out instead of made (seen with small models)."""
    return bool(text) and _WRITTEN_CALL.search(text or "") is not None


@dataclass(frozen=True)
class _Outcome:
    """How one agent session ended."""

    ok: bool
    text: str | None
    error: str | None


@dataclass(frozen=True)
class RunStores:
    runs: RunRepo
    projects: ProjectRepo
    agent_settings: AgentSettingsRepo
    cost: CostService
    budget: BudgetService
    inbox: InboxService
    gate: StageGate
    audit: ContextAudit = field(default_factory=lambda: ContextAudit(Path(), enabled=False))
    repos: ProjectRepos | None = None  # a project's repos: an architecture run may work on any of them
    build_models: BuildModels | None = None  # a ticket's build model; None: the agent's
    git: GitOps | None = None  # records a build run's git state when it ends; None: not recorded


@dataclass(frozen=True)
class _Setup:
    """A run's start: its workspace, task, what it may read (build: its context pack) and touch, and its
    build windows."""

    workspace: Path
    task: str
    scope: AccessScope | None = None
    readable: dict[str, tuple[int, int] | None] | None = None
    wins: list[Window] = field(default_factory=list)


@dataclass(frozen=True)
class RunConfig:
    skills_dir: Path
    models: dict[str, str]  # default model per agent
    max_turns: int
    fx_db: Path
    backend: str = "api"
    tickets_root: Path | None = (
        None  # ticket worktrees (limo.vcs.worktrees); None: always the project workspace
    )
    build_window: int = 0  # plan steps per build session; 0: the whole build in one session
    views_root: Path | None = None  # multi-repo plan views (limo.vcs.views); None: never
    workers: int = 1  # runs at the same time (max_concurrent_tickets)
    architecture_root: Path | None = None  # architecture worktrees; None: the repo's workspace
    command_timeout_s: float = 600.0  # shown on a run's activity: when a quiet command is killed
    run_timeout_s: float = 1800.0  # shown on a run's activity: when a quiet session is killed


@dataclass(frozen=True)
class Backends:
    """How runs talk to Claude: the Messages API loop (ADR-6) or local `claude -p` sessions (ADR-14)."""

    llm: LlmClient
    cli: CliRunner | None = None
    activity: RunActivity = field(default_factory=RunActivity)  # what a run is doing now (live view)


class RunService:
    def __init__(
        self, stores: RunStores, backends: Backends, tools: ToolBox, config: RunConfig, events: EventBus
    ) -> None:
        self._stores = stores
        self._llm = backends.llm
        self._cli = backends.cli
        self._activity = backends.activity
        self._tools = tools
        self._config = config
        self._events = events
        self._pool = ThreadPoolExecutor(max_workers=max(1, config.workers), thread_name_prefix="limo-run")
        self._after: dict[str, AfterRun] = {}
        self._ended: dict[str, Callable[[Run], None]] = {}

    def after_success(self, agent: str, hook: AfterRun) -> None:
        """Call `hook` on the worker thread once a run of `agent` has succeeded (e.g. publish its files)."""
        self._after[agent] = hook

    def after_end(self, agent: str, hook: Callable[[Run], None]) -> None:
        """Call `hook` on the worker thread once a session of `agent` ended, however it ended (clean up)."""
        self._ended[agent] = hook

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)

    def start(self, project_name: str, data: RunIn) -> Run:
        project = self._stores.projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        if data.agent in ("spec", "guide") and data.requirement is None:
            raise Unprocessable("requirement_required", f"a {data.agent} run needs a requirement (RQ-n)")
        model = self._model(project, data)
        attempts = self._stores.runs.count_attempts(project.id, data.requirement, data.ticket, data.agent)
        attempt = attempts + 1
        run = Run(
            id=uuid4().hex,
            project=project_name,
            agent=data.agent,
            requirement=data.requirement,
            ticket=data.ticket,
            status="queued",
            model=model,
            output=None,
            error=None,
            created_at=datetime.now(UTC).isoformat(),
            finished_at=None,
            args=data.args,
            ticket_status=data.ticket_status,
            note=data.note,
            attempt=attempt,
        )
        self._stores.runs.insert(run, project.id)
        self._events.publish("run.started", project.id, _payload(run))
        self._pool.submit(self._execute, run, project.id)
        return run

    def _model(self, project: Project, data: RunIn) -> str:
        """A ticket's build: its own build model; any other run: the agent's."""
        if data.agent == "build" and data.ticket and self._stores.build_models is not None:
            return self._stores.build_models.resolve(project, data.ticket).model
        return self._stores.agent_settings.get(data.agent) or self._config.models[data.agent]

    def latest_for_requirement(self, project_id: str, agent: str, requirement: str) -> Run | None:
        return self._stores.runs.latest_for_requirement(project_id, agent, requirement)

    def runs_for_requirement(self, project_id: str, requirement: str) -> list[Run]:
        return self._stores.runs.for_requirement(project_id, requirement)

    def runs_for_agent(self, project_id: str, agent: str, limit: int) -> list[Run]:
        """The agent's latest runs on the project, newest first, with tokens and cost."""
        return [self.get(run.id) for run in self._stores.runs.for_agent(project_id, agent, limit)]

    def runs_with_args(self, project_id: str, agent: str, args: str) -> list[Run]:
        """The agent's runs with exactly these args, newest first, with tokens and cost."""
        return [self.get(run.id) for run in self._stores.runs.with_args(project_id, agent, args)]

    def batch_plans_of(self, project_id: str, ticket: str) -> list[Run]:
        """Batch plan runs that planned the ticket among others (their note names the tickets), newest first:
        shared, so they are not among its own runs and their cost is not the ticket's."""
        batches = self._stores.runs.with_args(project_id, "plan", "batch")
        return [self.get(r.id) for r in batches if ticket in (r.note or "").split()]

    def runs_for_ticket(self, project_id: str, ticket: str) -> list[Run]:
        """Every run of one ticket, newest first, with tokens and cost."""
        return [self.get(run.id) for run in self._stores.runs.for_ticket(project_id, ticket)]

    def ticketed_at(self, project_id: str, requirement: str, before: str | None) -> str | None:
        """When the requirement's tickets were last written before `before` (the ticket's first run or move):
        the newest spec run that succeeded by then; with no activity yet, the newest one at all."""
        specs = [
            r.finished_at
            for r in self._stores.runs.for_requirement(project_id, requirement)
            if r.agent == "spec" and r.status == "succeeded" and r.finished_at
        ]
        earlier = [at for at in specs if before is None or at <= before]
        return earlier[0] if earlier else None

    def ticket_extra_spend(self, project_id: str, ticket: str) -> list[TicketSpend]:
        """What the ticket cost outside its own runs (a token audit of it, batch plan shares, Summarize)."""
        return self._stores.cost.ticket_extra(project_id, ticket)

    def latest_for_ticket(self, project_id: str, ticket: str) -> Run | None:
        return self._stores.runs.latest_for_ticket(project_id, ticket)

    def last_plan_at(self, project_id: str, ticket: str) -> str | None:
        """When the ticket's newest plan run started (its latest plan revision), or None."""
        runs = self._stores.runs.for_ticket(project_id, ticket)
        return next((run.created_at for run in runs if run.agent == "plan"), None)

    def fail_timed_out(self, project_id: str, cutoff_iso: str) -> int:
        run_ids = self._stores.runs.active_older_than(project_id, cutoff_iso)
        for run_id in run_ids:
            self._stores.runs.finish(run_id, "failed", None, "timeout")
            self._events.publish("run.finished", project_id, {"run_id": run_id})
        return len(run_ids)

    def get(self, run_id: str) -> Run:
        run = self._stores.runs.get(run_id)
        if run is None:
            raise NotFound("run_not_found", f"run {run_id} not found")
        tokens, cost = self._stores.cost.run_summary(run_id)
        calls = self._stores.runs.tool_call_count(run_id)
        git = self._stores.runs.git(run_id)
        return run.model_copy(update={"tokens": tokens, "cost": cost, "tool_calls": calls, "git": git})

    def activity(self, run_id: str) -> RunActivityView:
        """What the run is doing now: its live session's latest events, tool calls in flight, processes,
        latest finished tool calls and the timeouts that end a quiet run."""
        run = self.get(run_id)
        live = self._activity.view(run_id) if run.status in ("queued", "running") else None
        story, states = self._activity.story(run_id)
        return RunActivityView(
            run_id=run.id,
            status=run.status,
            created_at=run.created_at,
            now=datetime.now(UTC).isoformat(),
            session_started_at=live.started_at if live else None,
            last_event_at=live.last_event_at if live else None,
            events=live.events if live else [],
            in_flight=live.calls if live else [],
            processes=live.processes if live else [],
            last_calls=self._stores.runs.last_tool_calls(run_id, 10),
            command_timeout_s=self._config.command_timeout_s,
            run_timeout_s=self._config.run_timeout_s,
            story=story,
            steps=self._plan_steps(run, states),
        )

    def _plan_steps(self, run: Run, states: dict[str, StepState]) -> list[PlanStep]:
        """A build's plan steps with how far this run got (a review fix pass has none)."""
        if run.agent != "build" or run.ticket is None or (run.args or "").startswith(FIX_ARGS):
            return []
        project = self._stores.projects.get_by_name(run.project)
        plan = Path(project.workspace) / plan_rel(run.ticket) if project is not None else None
        if plan is None or not plan.is_file():
            return []
        steps = [
            PlanStep(id=sid, title=title, state="earlier" if earlier else states.get(sid, "pending"))
            for sid, title, earlier in plan_steps(plan.read_text())
        ]
        for extra, title in (
            ("final check", "Final check: lint and functional tests"),
            ("doc updates", "Doc updates"),
        ):
            if extra in states:
                steps.append(PlanStep(id=extra, title=title, state=states[extra]))
        return steps

    def tool_calls(self, run_id: str) -> list[ToolCall]:
        self.get(run_id)
        return self._stores.runs.tool_calls(run_id)

    def ran(self, project_id: str, agent: str, args: str, ticket: str) -> bool:
        """A run of `agent` with these args was started for the ticket."""
        return any(r.ticket == ticket for r in self._stores.runs.with_args(project_id, agent, args))

    def agent_active(self, agent: str) -> bool:
        return self._stores.runs.agent_active(agent)

    def active_count(self) -> int:
        return self._stores.runs.active_count()

    def active_tickets(self, project_id: str) -> set[str]:
        """Tickets of the project with a queued or running run."""
        return {t for _, p, t in self._stores.runs.active_runs() if p == project_id and t is not None}

    def _execute(self, run: Run, project_id: str) -> None:
        try:
            self._stores.runs.set_status(run.id, "running")
            self._events.publish("run.updated", project_id, _payload(run))
            self._run(run)
        except LlmError as e:
            self._stores.runs.finish(run.id, "failed", None, f"llm_error: {e}")
        except Exception as e:
            self._stores.runs.finish(run.id, "failed", None, f"internal_error: {e}")
        finally:
            self._events.publish("run.finished", project_id, _payload(run))

    def _finish(self, run: Run, ok: bool, text: str | None, error: str | None) -> None:
        """Record the run's end; a success first goes through the agent's after-success hook, if any."""
        hook = self._after.get(run.agent)
        if ok and hook is not None:
            error = hook(run.model_copy(update={"output": text}))
            ok = error is None
        if ok:
            self._stores.gate.before_success(run)  # Manual mode may hold the ticket for approval
        self._stores.runs.finish(run.id, "succeeded" if ok else "failed", text, error)

    def _run(self, run: Run) -> None:
        project = self._stores.projects.get_by_name(run.project)
        if project is None:
            self._stores.runs.finish(run.id, "failed", None, f"project not found: {run.project}")
            return
        setup = self._setup(run, project)
        if isinstance(setup, str):
            self._stores.runs.finish(run.id, "failed", None, setup)
            return
        ref = CallRef(run.id, project.id, run.agent, run.ticket, _billed_ticket(run))
        env = {
            "FX_DB": str(self._config.fx_db),
            "FX_SCOPE": project.name,
            "FX_MOVE_BY": run.agent,
            "FX_MOVE_RUN": run.id,
        }
        if run.agent == "qa" and run.ticket is not None:
            env[QA_DIR] = str(Path(project.workspace) / qa_rel(run.ticket, run.args))
        agent_dir = self._config.skills_dir / run.agent
        ctx = ToolContext(
            run.agent,
            setup.workspace,
            agent_dir,
            setup.readable,
            env=env,
            scope=setup.scope,
            project=project.name,
            ticket=run.ticket,
        )
        start = self._git_start(run, setup.workspace)
        ended = self._ended.get(run.agent)
        try:
            if setup.wins and run.ticket is not None:
                outcome = self._windowed(run, ctx, ref, setup.task, setup.wins)
            else:
                outcome = self._session(run, ctx, ref, setup.task, 1)
        finally:
            if ended is not None:
                ended(run)
        self._record_git(run, setup.workspace, start)
        if outcome.ok:
            self._finish(run, True, outcome.text, None)
        else:
            self._stores.runs.finish(run.id, "failed", outcome.text, outcome.error)

    def _git_start(self, run: Run, workspace: Path) -> str | None:
        """The commit a build run starts from (after the engine's merges); None: not recorded."""
        if self._stores.git is None or run.agent != "build" or run.ticket is None:
            return None
        try:
            return self._stores.git.head(workspace)
        except GitError:
            return None

    def _record_git(self, run: Run, workspace: Path, start: str | None) -> None:
        """A build run's worktree as it ended: files left uncommitted, commits made since `start`, and the
        branch's commits not on origin yet."""
        git = self._stores.git
        if git is None or start is None:
            return
        try:
            files = [f for f in git.dirty_paths(workspace) if f.rstrip("/") not in LINKED]
            state = RunGit(
                uncommitted=len(files),
                files=files[:GIT_FILES],
                commits=git.count_since(workspace, start),
                unpushed=git.ahead_of_origin(workspace),
            )
        except GitError as e:
            log.warning("run %s: git state not recorded: %s", run.id, e)
            return
        self._stores.runs.set_git(run.id, state)

    def _setup(self, run: Run, project: Project) -> "_Setup | str":
        """Where the run works, what it may touch and its task; or why it cannot start."""
        workspace = stage_workspace(
            self._config.tickets_root, project, run.agent, run.ticket, self._config.views_root
        )
        setup = _Setup(workspace, _task(run))
        if run.agent == "build" and run.ticket is not None:
            if (run.args or "").startswith(FIX_ARGS):  # one session over the worktree, led by the comments
                preloads = review_preloads(setup.workspace, run.ticket)
                self._record_preloads(run, preloads)
                return replace(setup, task=preload_task(setup.task, preloads))
            return self._build_setup(run.ticket, setup)
        if run.agent == "plan":
            return self._plan_setup(run, project, setup)
        if run.agent == "spec" and run.requirement is not None:
            preloads = spec_preloads(workspace, run.requirement)
            self._record_preloads(run, preloads)
            return replace(
                setup, scope=spec_scope(run.requirement), task=spec_task(run.requirement, preloads)
            )
        if run.agent == "guide" and run.requirement is not None:
            preloads = guide_preloads(workspace, run.requirement)
            self._record_preloads(run, preloads)
            task = guide_task(run.requirement, preloads)
            return replace(setup, scope=guide_scope(run.requirement), task=task)
        if run.agent == "auditor":
            scope = (run.args or "").removeprefix("audit=").upper()
            preloads = auditor_preloads(workspace, scope)
            if not preloads:
                return f"audit files not found: {scope}"
            self._record_preloads(run, preloads)
            return replace(setup, scope=auditor_scope(scope), task=auditor_task(scope, preloads))
        return self._other_setup(run, project, setup)

    def _other_setup(self, run: Run, project: Project, setup: "_Setup") -> "_Setup | str":
        if run.agent == "troubleshooter":
            return self._troubleshoot_setup(run, project)
        if run.agent in ("qa", "docs") and run.ticket is not None:
            return self._proof_setup(run, run.ticket, setup)
        if run.agent == "architecture":
            workspace = self._architecture_workspace(project, run, setup.workspace)
            preloads = architecture_preloads(workspace)
            self._record_preloads(run, preloads)
            task = architecture_task(run_mode(run.args), run.note, preloads)
            return _Setup(workspace, task, scope=architecture_scope(run_mode(run.args)))
        return replace(setup, scope=FIXED_SCOPES.get(run.agent))

    def _proof_setup(self, run: Run, ticket: str, setup: "_Setup") -> "_Setup":
        """QA and Docs start from what the ticket asks and what Build changed; each writes only its own."""
        preloads = proof_preloads(setup.workspace, ticket)
        self._record_preloads(run, preloads)
        scope = qa_scope(ticket, run.args) if run.agent == "qa" else docs_scope(ticket)
        return replace(setup, scope=scope, task=preload_task(setup.task, preloads))

    def _troubleshoot_setup(self, run: Run, project: Project) -> "_Setup | str":
        """Its view of links (made just before the run) and the records written for it."""
        ticket = args_ticket(run.args)
        views = self._config.views_root
        if ticket is None or views is None:
            return f"not a troubleshoot run: {run.args}"
        view = view_path(views, project.name, ticket)
        preloads = troubleshoot_preloads(view, ticket)
        if not preloads:
            return f"troubleshoot records not found: {ticket}"
        self._record_preloads(run, preloads)
        task = troubleshoot_task(ticket, view, preloads)
        return _Setup(view, task, scope=troubleshoot_scope(ticket))

    def _build_setup(self, ticket: str, setup: "_Setup") -> "_Setup | str":
        """Build reads anything: a context-pack file read with no range asked returns the pack's range (a
        hint; it asks for more when it needs it). A long build runs window by window."""
        plan = plan_rel(ticket)
        if not (setup.workspace / plan).is_file():
            return f"plan not found: {plan}"
        plan_text = (setup.workspace / plan).read_text()
        pack = parse_context_pack(plan_text)
        edited = dict.fromkeys(step_files(plan_text) | doc_files(plan_text))
        progress = {progress_rel(ticket): None}
        readable: dict[str, tuple[int, int] | None] = {
            **pack,
            **edited,
            **progress,
            plan: None,
            "context/INDEX.md": None,
        }
        return replace(setup, readable=readable, wins=windows(plan_text, self._config.build_window))

    def _plan_setup(self, run: Run, project: Project, setup: "_Setup") -> "_Setup":
        """One ticket's plan (or re-plan), or the batch that plans the Board's planning column at once."""
        skill_dir = self._config.skills_dir / "plan"
        if run.args == BATCH and self._config.views_root is not None:
            workspace = self._config.views_root / project.name / BATCH
            tickets = (run.note or "").split()
            repos = view_repos(workspace) or [project.name]
            preloads = batch_preloads(workspace, skill_dir, tickets, repos)
            self._record_preloads(run, preloads)
            return _Setup(
                workspace, preload_task(batch_task(tickets, repos), preloads), scope=PLAN_VIEW_SCOPE
            )
        if run.ticket is None:
            return setup
        view = view_repos(setup.workspace)
        preloads = plan_preloads(setup.workspace, skill_dir, run.ticket, view)
        self._record_preloads(run, preloads)
        task = preload_task(setup.task if view is None else view_task(setup.task, view), preloads)
        return replace(setup, task=task, scope=None if view is None else PLAN_VIEW_SCOPE)

    def _architecture_workspace(self, project: Project, run: Run, default: Path) -> Path:
        """The repo's architecture worktree (on its open architecture branch), else the repo's workspace."""
        name = run_repo(run.args)
        root = self._config.architecture_root
        if root is not None:
            path = architecture_workspace(root, project.id, name or project.name)
            if path.is_dir():
                return path
        if name is None or self._stores.repos is None:
            return default
        return Path(self._stores.repos.get(project, name).workspace)

    def _session(self, run: Run, ctx: ToolContext, ref: CallRef, task: str, n: int) -> _Outcome:
        self._activity.session_started(run.id, ctx.workspace)
        try:
            if self._config.backend == "claude-cli" and self._cli is not None:
                outcome = self._cli_session(run, ctx, ref, task, n)
            else:
                outcome = self._loop(run, ctx, ref, task, n)
        finally:
            self._activity.session_ended(run.id)
        if outcome.ok and written_call(outcome.text):  # not a success: the call it meant never ran
            return _Outcome(False, outcome.text, WRITTEN_CALL_ERROR)
        return outcome

    def _windowed(self, run: Run, ctx: ToolContext, ref: CallRef, task: str, wins: list[Window]) -> _Outcome:
        """A fresh session per window of plan steps; the next starts only if this one passed its last step."""
        progress = progress_rel(run.ticket or "")
        (ctx.workspace / progress).unlink(missing_ok=True)
        outcome = _Outcome(False, None, "no build window ran")
        for n, window in enumerate(wins, start=1):
            summary = "final window" if window.final else "fresh session"
            target = f"{window.first}..{window.last}"
            mark = ToolCall(seq=0, name="window", target=target, status="ok", summary=summary)
            self._stores.runs.add_tool_call(run.id, mark)
            outcome = self._session(run, ctx, ref, f"{task}\n{window.task(progress)}", n)
            if not outcome.ok or window.final or not window_passed(ctx.workspace / progress, window):
                return outcome
        return outcome

    def _record_preloads(self, run: Run, preloads: list[Preload]) -> None:
        """Each file put into the prompt shows in the run's log as a `preload` call."""
        for preload in preloads:
            lines = len(preload.text.splitlines())
            summary = f"{lines} lines, {len(preload.text)} chars"
            call = ToolCall(seq=0, name="preload", target=preload.path, status="ok", summary=summary)
            self._stores.runs.add_tool_call(run.id, call)

    def _cli_session(self, run: Run, ctx: ToolContext, ref: CallRef, task: str, n: int) -> _Outcome:
        cli = self._cli
        if cli is None:
            return _Outcome(False, None, "no claude-cli backend")
        budget = self._stores.budget.remaining_usd(ref)
        if budget is not None and budget < MIN_CLI_BUDGET_USD:
            return self._stop_for_budget(ref, self._stores.budget.exceeded(ref) or _left(budget))

        audit = self._audit(run, task, n)

        def on_event(event: dict[str, Any]) -> None:
            self._activity.event(run.id, event)
            if audit is not None:
                audit.write(event)
            if event.get("type") == "assistant":
                self._events.publish("run.updated", ref.project_id, _payload(run))

        result = cli.run(run, ctx, task, budget, on_event)
        self._stores.cost.record_billed(ref, n, run.model, result.usage, result.cost_micros)
        self._events.publish("cost.updated", ref.project_id, {"run_id": run.id})
        if not result.ok and CLI_BUDGET_SPENT in (result.error or ""):
            # the session used up what was left (`--max-budget-usd`): a budget hold for a human to raise, not
            # a crash; retries would start with nothing left and stop again
            left = f" (${budget:.2f} was left)" if budget is not None else ""
            spent = self._stores.budget.exceeded(ref) or f"budget reached during the session{left}"
            return self._stop_for_budget(ref, spent)
        return _Outcome(result.ok, result.text, None if result.ok else result.error)

    def _loop(self, run: Run, ctx: ToolContext, ref: CallRef, task: str, n: int) -> _Outcome:
        system = (self._config.skills_dir / run.agent / "SKILL.md").read_text()
        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
        seq = self._stores.runs.last_tool_seq(run.id)
        audit = self._audit(run, task, n)
        call_no = nudges = 0
        for _ in range(self._config.max_turns):
            request = LlmRequest(run.model, system, list(messages), self._tools.specs(run.agent))
            resp = self._llm.create(request)
            call_no += 1
            self._stores.cost.record(ref, call_no, resp.model, resp.usage)
            self._events.publish("cost.updated", ref.project_id, {"run_id": run.id})
            reason = self._stores.budget.exceeded(ref)
            if reason:
                return self._stop_for_budget(ref, reason)
            messages.append({"role": "assistant", "content": resp.content})
            said = _assistant_event(call_no, resp.content, resp.usage)
            self._activity.event(run.id, said)
            if audit is not None:
                audit.write(said)
            uses = [b for b in resp.content if b.get("type") == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                text = "\n".join(b["text"] for b in resp.content if b.get("type") == "text")
                ok = resp.stop_reason == "end_turn"
                if ok and written_call(text) and nudges < WRITTEN_CALL_NUDGES:
                    nudges += 1  # tell it so, once or twice, rather than end on a call that never ran
                    messages.append({"role": "user", "content": WRITTEN_CALL_NUDGE})
                    continue
                return _Outcome(ok, text, None if ok else f"stop: {resp.stop_reason}")
            results: list[dict[str, Any]] = []
            for use in uses:
                seq += 1
                results.append(self._tool_result(run, ctx, use, seq))
            messages.append({"role": "user", "content": results})
            answered = {"type": "user", "message": {"role": "user", "content": results}}
            self._activity.event(run.id, answered)
            if audit is not None:
                audit.write(answered)
        return _Outcome(False, None, "max turns reached")

    def _audit(self, run: Run, task: str, n: int) -> AuditSession | None:
        """This session's transcript while the context audit is on (ADR-22)."""
        if not self._stores.audit.enabled:
            return None
        prompt = self._config.skills_dir / run.agent / "SKILL.md"
        header = {
            "run_id": run.id,
            "agent": run.agent,
            "model": run.model,
            "session": n,
            "system_prompt_chars": len(prompt.read_text()) if prompt.is_file() else 0,
            "tools_chars": len(json.dumps(self._tools.specs(run.agent))),
            "task": task,
        }
        return self._stores.audit.session(run.id, header)

    def _stop_for_budget(self, ref: CallRef, reason: str) -> _Outcome:
        if ref.ticket is not None:
            self._stores.inbox.hold(NewHold(ref.project_id, ref.ticket, "budget", reason))
        return _Outcome(False, None, f"budget: {reason}")

    def _tool_result(self, run: Run, ctx: ToolContext, use: dict[str, Any], seq: int) -> dict[str, Any]:
        call_id = self._activity.tool_started(run.id, use["name"], use["input"])
        try:
            outcome: ToolOutcome = self._tools.call(ctx, use["name"], use["input"])
        finally:
            self._activity.tool_finished(run.id, call_id)
        call = ToolCall(
            seq=seq,
            name=use["name"],
            target=outcome.target,
            status=outcome.status,
            summary=call_summary(outcome.text, outcome.status),
        )
        self._stores.runs.add_tool_call(run.id, call)
        content: str | list[dict[str, Any]] = outcome.text
        if outcome.image is not None:
            source = {"type": "base64", "media_type": outcome.image[0], "data": outcome.image[1]}
            content = [{"type": "text", "text": outcome.text}, {"type": "image", "source": source}]
        return {
            "type": "tool_result",
            "tool_use_id": use["id"],
            "content": content,
            "is_error": outcome.status != "ok",
        }
