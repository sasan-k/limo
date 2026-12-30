import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI

from limo.agents.activity import RunActivity
from limo.agents.agent_cli import AgentCliRepo, AgentCliSettings
from limo.agents.agent_service import AgentService
from limo.agents.build_model import BuildModels, TicketModelRepo
from limo.agents.cli_runner import CliConfig, CliRunner
from limo.agents.mcp import McpGateway
from limo.agents.model_list import ModelCatalog, ModelListRepo
from limo.agents.registry import AgentRegistry
from limo.agents.repo import RunRepo
from limo.agents.reports import RunReports
from limo.agents.service import Backends, RunConfig, RunService, RunStores
from limo.agents.settings_repo import AgentSettingsRepo
from limo.agents.tools import ToolBox
from limo.api.agent_cli_routes import agent_cli_router
from limo.api.agents_routes import agents_router
from limo.api.approvals_routes import approvals_router
from limo.api.architecture_routes import architecture_router
from limo.api.audit_routes import audit_router, token_audit_router
from limo.api.board_routes import board_router
from limo.api.budget_routes import budget_router
from limo.api.cards_routes import cards_router
from limo.api.checks_routes import checks_router
from limo.api.cost_routes import cost_router
from limo.api.engine_routes import engine_router
from limo.api.errors import install_error_handlers
from limo.api.events import events_router
from limo.api.inbox_routes import inbox_router
from limo.api.incidents_routes import incidents_router
from limo.api.mcp_routes import mcp_router
from limo.api.projects_routes import projects_router, repos_router
from limo.api.prompts_routes import prompts_router
from limo.api.requirements_routes import requirements_router
from limo.api.runner_routes import runner_router
from limo.api.runs_routes import runs_router
from limo.api.summary_routes import summary_router
from limo.api.switch_routes import switch_router
from limo.approvals.gate import ApprovalGate
from limo.approvals.repo import ApprovalRepo
from limo.approvals.service import ApprovalService
from limo.architecture.service import ArchitectureService, ArchitectureStores
from limo.artifacts.repo import ArtifactBranchRepo
from limo.artifacts.service import ArtifactReviews, ReviewStores
from limo.artifacts.todos import ReviewTodoRepo
from limo.audit.digest import render_digest
from limo.audit.recorder import ContextAudit
from limo.audit.service import TokenAuditService
from limo.board.moves import MoveRepo
from limo.board.service import BoardService
from limo.budget.repo import BudgetRepo
from limo.budget.service import BudgetService
from limo.cards.repo import CardRepo
from limo.cards.service import AgentCardService
from limo.checks.repo import CheckRepo
from limo.checks.service import CheckDeps, CheckService
from limo.common.constants import AGENT_NAMES
from limo.config import REPO_ROOT, Settings
from limo.cost.pricing import to_micros
from limo.cost.repo import PriceRepo, UsageRepo
from limo.cost.service import CostService
from limo.events.bus import EventBus
from limo.executor.local import LocalExecutor
from limo.executor.ports import Executor
from limo.hosts.github import GitHubHost
from limo.hosts.gitlab import GitLabHost
from limo.hosts.glab_cli import GlabGitLabHost
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.issues import IssueService
from limo.hosts.repo import MergeRequestRepo
from limo.hosts.router import Host, RoutedHost
from limo.inbox.repo import HoldRepo
from limo.inbox.service import InboxService
from limo.incidents.apply import ActionApplier, TicketHands
from limo.incidents.audit import ResolverAuditor
from limo.incidents.repo import IncidentRepo
from limo.incidents.service import IncidentDeps, IncidentService
from limo.llm.anthropic_client import AnthropicLlm
from limo.llm.claude_cli import ClaudeCli
from limo.llm.ports import AgentCli, LlmClient
from limo.projects.admin import AdminPaths, AdminStores, ProjectAdmin
from limo.projects.cloning import Cloner
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo, RepoRepo
from limo.projects.reviewers import AutoMergeRepo, LabelRepo, ReviewerRepo
from limo.projects.service import ProjectService
from limo.projects.ticket_repos import ProjectRepos
from limo.prompts.repo import PromptSaveRepo
from limo.prompts.service import PromptService
from limo.requirements.archive import ArchiveStores, RequirementArchive
from limo.requirements.cancel import CancelStores, RequirementCancel
from limo.requirements.index import BoardRequirementIndex
from limo.requirements.publish import RequirementPublisher
from limo.requirements.repo import RequirementRepo
from limo.requirements.service import RequirementLinks, RequirementService
from limo.runner.loop import LoopConfig, RunnerLoop
from limo.runner.recovery import RecoveryService
from limo.runner.repo import QueueRepo, StartedRepo
from limo.runner.service import RunnerDeps, RunnerService
from limo.runner.shipping import ShippingService, ShipStores
from limo.runner.tickets import TicketBoard, TicketRef
from limo.store.db import migrate
from limo.store.switches import SwitchRepo
from limo.summary.diagnose import AuditSources, DiagnosePaths, TroubleshootAgent
from limo.summary.repo import SummaryRepo
from limo.summary.service import SummarySources, TicketSummarizer, api_backend, cli_backend
from limo.summary.troubleshoot import TroubleshootReport, TroubleshootSources
from limo.vcs.git import GitOps
from limo.vcs.ticket_branches import TicketBranchRepo
from limo.vcs.views import PlanViews
from limo.vcs.worktrees import TicketWorkspaces


@dataclass(frozen=True)
class Deps:
    executor: Executor
    llm: LlmClient
    host: Host | None = None
    cli: AgentCli | None = None


def gitlab_host(settings: Settings, executor: Executor) -> Host:
    """GitLab through the glab CLI (its own login, no token here), or the REST API with GITLAB_TOKEN."""
    if settings.gitlab_auth() == "glab":
        return GlabGitLabHost(executor, Path.home(), settings.host_timeout_s, settings.glab_bin)
    return GitLabHost(settings.gitlab_token, settings.gitlab_api_url, settings.host_timeout_s)


def _engine_log(path: Path) -> None:
    """`<data dir>/engine.log`: the engine's own lines at INFO and up (every MR check and what it decided
    about the resolver), 5 MB × 3 files. One such file at a time: an app built again (tests) replaces it."""
    limo_log = logging.getLogger("limo")
    limo_log.setLevel(logging.INFO)
    for old in [h for h in limo_log.handlers if getattr(h, "limo_engine_log", False)]:
        limo_log.removeHandler(old)
        old.close()
    handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.limo_engine_log = True  # type: ignore[attr-defined]
    limo_log.addHandler(handler)


def create_app(settings: Settings, deps: Deps | None = None) -> FastAPI:
    deps = deps or Deps(
        executor=LocalExecutor(path_prefix=settings.scripts_dir, trusted=settings.data_dir),
        llm=AnthropicLlm(settings.anthropic_api_key),
    )
    host = deps.host or RoutedHost(
        GitHubHost(settings.github_token, settings.github_api_url, settings.host_timeout_s),
        gitlab_host(settings, deps.executor),
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    _engine_log(settings.data_dir / "engine.log")
    migrate(settings.db_path)
    RecoveryService(
        RunRepo(settings.db_path),
        ProjectRepo(settings.db_path),
        GitOps(deps.executor, settings.command_timeout_s),
        settings.tickets_dir,
    ).recover()
    events = EventBus()
    cloner = Cloner(deps.executor, settings.command_timeout_s)
    projects = ProjectService(ProjectRepo(settings.db_path), cloner, settings.workspaces_dir)
    agent_settings = AgentSettingsRepo(settings.db_path)
    switches = SwitchRepo(settings.db_path)  # engine switches set in Settings (triage)
    usage = UsageRepo(settings.db_path)
    project_names = ProjectRepo(settings.db_path)

    def ticket_changed(ref: TicketRef, status: str) -> None:
        """Open pages refetch the board and the Inbox (a merge ends what waited on the ticket)."""
        project = project_names.get_by_name(ref.project)
        payload: dict[str, object] = {"ticket": ref.ticket, "status": status}
        events.publish("ticket.changed", project.id if project else None, payload)

    board = TicketBoard(deps.executor, settings.db_path, settings.command_timeout_s, ticket_changed)
    cost = CostService(
        PriceRepo(settings.db_path),
        usage,
        ProjectRepo(settings.db_path),
        BoardRequirementIndex(board, RequirementRepo(settings.db_path)),
    )
    budget = BudgetService(
        BudgetRepo(settings.db_path),
        usage,
        ProjectRepo(settings.db_path),
        (to_micros(settings.default_ticket_budget), to_micros(settings.default_agent_budget)),
    )
    inbox = InboxService(HoldRepo(settings.db_path))
    models = {agent: settings.model_for(agent) for agent in AGENT_NAMES}
    tools = ToolBox(deps.executor, settings.command_timeout_s, settings.exclusive_commands, settings.db_path)
    activity = RunActivity()
    gateway = McpGateway(tools, RunRepo(settings.db_path), activity)
    agent_cli = AgentCliSettings(
        AgentCliRepo(settings.db_path),
        settings.claude_auth,
        settings.anthropic_api_key,
        settings.claude_settings,
    )
    agent_cli_backend = deps.cli or ClaudeCli(settings.claude_bin, agent_cli.auth_env)
    cli = CliRunner(
        agent_cli_backend,
        gateway,
        CliConfig(
            settings.engine_url,
            settings.agent_cwd,
            settings.data_dir / "mcp",
            settings.run_timeout_s,
            settings.command_timeout_s,
        ),
    )
    approval_repo = ApprovalRepo(settings.db_path)
    project_repos = ProjectRepos(RepoRepo(settings.db_path))
    audit = ContextAudit(settings.transcripts_dir, settings.context_audit)
    audit.prune(settings.transcript_days)
    build_models = BuildModels(
        TicketModelRepo(settings.db_path), agent_settings, settings.build_models, models["build"]
    )
    runs = RunService(
        RunStores(
            RunRepo(settings.db_path),
            ProjectRepo(settings.db_path),
            agent_settings,
            cost,
            budget,
            inbox,
            ApprovalGate(approval_repo, ProjectRepo(settings.db_path), board),
            audit,
            project_repos,
            build_models,
            GitOps(deps.executor, settings.command_timeout_s),
        ),
        Backends(deps.llm, cli, activity),
        tools,
        RunConfig(
            settings.skills_dir,
            models,
            settings.max_turns,
            fx_db=settings.db_path,
            backend=settings.agent_backend,
            tickets_root=settings.tickets_dir,
            build_window=settings.build_window_steps,
            views_root=settings.views_dir,
            workers=settings.max_concurrent_tickets,
            architecture_root=settings.architecture_dir,
            command_timeout_s=settings.command_timeout_s,
            run_timeout_s=settings.run_timeout_s,
        ),
        events,
    )
    git = GitOps(deps.executor, settings.command_timeout_s)
    workspace_lock = threading.RLock()  # one git checkout per project: runner steps and architecture
    worktrees = TicketWorkspaces(git, settings.tickets_dir, project_repos, TicketBranchRepo(settings.db_path))
    views = PlanViews(settings.views_dir, settings.tickets_dir, project_repos, git)
    reviewers = ReviewerRepo(settings.db_path)
    labels = LabelRepo(settings.db_path)
    auto_merge = AutoMergeRepo(settings.db_path)
    review_todos = ReviewTodoRepo(settings.db_path)
    shipping = ShippingService(
        git,
        host,
        ShipStores(
            MergeRequestRepo(settings.db_path),
            reviewers,
            IssueRepo(settings.db_path),
            labels,
            auto_merge,
            IncidentRepo(settings.db_path),
            settings.review_round_limit,
            settings.review_after_pipeline,
            review_todos,
            MoveRepo(settings.db_path),
        ),
        board,
        worktrees,
    )

    def host_view(name: str, ticket: str, query: str) -> str:
        project = project_names.get_by_name(name)
        return shipping.host_view(project, ticket, query) if project else f"no project {name}"

    tools.set_host_view(host_view)
    checks = CheckService(
        CheckDeps(
            CheckRepo(settings.db_path),
            project_names,
            board,
            runs,
            approval_repo,
            MergeRequestRepo(settings.db_path),
            shipping,
            worktrees,
            git,
            settings.scripts_dir,
        ),
        qa_on=lambda: settings.qa_stage,
        docs_on=lambda: switches.get("docs", settings.docs_stage),
    )
    shipping.hold_push(checks.holds)

    def reset_code(project: Project, ticket: str) -> None:
        worktrees.reset(project, ticket)
        checks.drop_fix(project, ticket)  # built whole again: old findings no longer apply

    incident_repo = IncidentRepo(settings.db_path)
    artifact_branches = ArtifactBranchRepo(settings.db_path)
    review_stores = ReviewStores(artifact_branches, review_todos, reviewers)
    reviews = ArtifactReviews(review_stores, host, project_repos)
    requirements = RequirementService(
        RequirementRepo(settings.db_path),
        ProjectRepo(settings.db_path),
        runs,
        board,
        RequirementLinks(
            events,
            RequirementPublisher(git, artifact_branches),
            reviews,
            QueueRepo(settings.db_path),
            host,
            git,
            TicketBranchRepo(settings.db_path),
            RequirementCancel(
                host,
                board,
                runs,
                git,
                CancelStores(
                    IssueRepo(settings.db_path),
                    MergeRequestRepo(settings.db_path),
                    QueueRepo(settings.db_path),
                    StartedRepo(settings.db_path),
                ),
            ),
            RequirementArchive(
                host,
                board,
                runs,
                project_repos,
                ArchiveStores(
                    IssueRepo(settings.db_path),
                    MergeRequestRepo(settings.db_path),
                    QueueRepo(settings.db_path),
                    StartedRepo(settings.db_path),
                    incident_repo,
                ),
            ),
        ),
    )
    applier = ActionApplier(
        board,
        host,
        IssueRepo(settings.db_path),
        incident_repo,
        TicketHands(
            shipping.add_review,
            reset_code,
            reply=shipping.reply,
            ask_approval=shipping.ask_approval,
            stall_wait=shipping.stall_wait,
            rerun_ci=shipping.rerun_ci,
            set_model=lambda p, t, m, why: build_models.set(p, t, m, "resolver", why),
            model_ids=lambda: [m.id for m in catalog.get().models] + list(settings.build_models.values()),
        ),
    )
    approvals = ApprovalService(
        approval_repo, ProjectRepo(settings.db_path), board, settings.approval_attempt_limit
    )
    incidents = IncidentService(
        IncidentDeps(
            incident_repo,
            runs,
            board,
            applier,
            host,
            IssueRepo(settings.db_path),
            ProjectRepo(settings.db_path),
            events=events,
            worktrees=worktrees,
            build_models=build_models,
            triage=settings.triage_feedback,
            triage_on=lambda: switches.get("triage", settings.triage_feedback),
            host_view=shipping.host_snapshot,
        ),
        settings.run_timeout_s,
    )
    # an MR with nothing new for checks in a row: the resolver first
    shipping.route_stall(incidents.stalled, incidents.stall_block)
    shipping.route_questions(incidents.questions)  # a fix pass's ❓ items: the resolver first
    runner = RunnerService(
        RunnerDeps(
            runs,
            ProjectRepo(settings.db_path),
            board,
            inbox,
            shipping,
            IssueService(host, IssueRepo(settings.db_path), board),
            incidents,
            issue_repo=IssueRepo(settings.db_path),
            requirements=requirements,
            queue=QueueRepo(settings.db_path),
            worktrees=worktrees,
            approvals=approvals,
            views=views,
            repos=project_repos,
            reviews=reviews,
            started=StartedRepo(settings.db_path),
            checks=checks,
            wait_for_requirement_merge=settings.wait_for_requirement_merge,
            verify_stage=settings.verify_stage,
        ),
        (settings.max_concurrent_tickets, settings.max_active_tickets),
        workspace_lock,
    )
    architecture = ArchitectureService(
        ProjectRepo(settings.db_path),
        runs,
        git,
        workspace_lock,
        ArchitectureStores(project_repos, artifact_branches, reviews, settings.architecture_dir),
    )
    loop = RunnerLoop(
        runner,
        ProjectRepo(settings.db_path),
        LoopConfig(settings.runner_tick_s, settings.host_poll_s, settings.runner_on_start),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        loop.start()
        yield
        loop.stop()
        runs.close()

    app = FastAPI(
        title="Limo", openapi_url="/api/openapi.json", docs_url=None, redoc_url=None, lifespan=lifespan
    )
    install_error_handlers(app)
    admin = ProjectAdmin(
        AdminStores(
            ProjectRepo(settings.db_path),
            RepoRepo(settings.db_path),
            RunRepo(settings.db_path),
            reviewers,
            labels,
            auto_merge,
        ),
        git,
        cloner,
        host,
        workspace_lock,
        AdminPaths(settings.tickets_dir, settings.repos_dir, settings.architecture_dir),
    )
    app.include_router(projects_router(projects, admin))
    app.include_router(repos_router(admin))
    app.include_router(engine_router(settings, switches=switches))
    app.include_router(
        agents_router(AgentService(AgentRegistry(settings.skills_dir), agent_settings, models))
    )
    app.include_router(cards_router(AgentCardService(CardRepo(settings.db_path), agent_settings, models)))
    board_service = BoardService(
        ProjectRepo(settings.db_path),
        board,
        runs,
        (
            QueueRepo(settings.db_path),
            MergeRequestRepo(settings.db_path),
            IssueRepo(settings.db_path),
            MoveRepo(settings.db_path),
            StartedRepo(settings.db_path),
        ),
        (build_models, settings.review_round_limit),
    )
    app.include_router(board_router(board_service))
    app.include_router(
        prompts_router(PromptService(settings.skills_dir, git, PromptSaveRepo(settings.db_path), events))
    )
    app.include_router(events_router(events, settings.sse_heartbeat_s))
    app.include_router(
        runs_router(
            runs,
            RunReports(RunRepo(settings.db_path), ProjectRepo(settings.db_path), settings.tickets_dir),
        )
    )
    app.include_router(cost_router(cost))
    app.include_router(runner_router(runner))
    app.include_router(switch_router(loop))
    app.include_router(mcp_router(gateway))
    auditor = ResolverAuditor(
        ProjectRepo(settings.db_path), IncidentRepo(settings.db_path), runs, MoveRepo(settings.db_path)
    )
    app.include_router(incidents_router(runner, auditor))
    summary_backend = (
        cli_backend(agent_cli_backend, settings.data_dir / "summary", settings.run_timeout_s)
        if settings.agent_backend == "claude-cli"
        else api_backend(deps.llm, PriceRepo(settings.db_path))
    )
    summary_sources = SummarySources(
        ProjectRepo(settings.db_path), board_service, auditor, SummaryRepo(settings.db_path), cost
    )
    troubleshoot = TroubleshootReport(
        TroubleshootSources(
            ProjectRepo(settings.db_path),
            board_service,
            auditor,
            MergeRequestRepo(settings.db_path),
            RunReports(RunRepo(settings.db_path), ProjectRepo(settings.db_path), settings.tickets_dir),
            worktrees,
        )
    )
    token_audit = TokenAuditService(
        ProjectRepo(settings.db_path),
        runs,
        BoardRequirementIndex(board, RequirementRepo(settings.db_path)),
        audit,
        settings.skills_dir,
    )
    diagnose = TroubleshootAgent(
        ProjectRepo(settings.db_path),
        runs,
        troubleshoot,
        DiagnosePaths(settings.views_dir, settings.tickets_dir, REPO_ROOT, settings.transcripts_dir),
        AuditSources(
            shipping.host_snapshot,
            lambda name, ticket: render_digest(token_audit.audit(name, ticket)),
            budget.ticket_over,
        ),
    )
    app.include_router(
        summary_router(TicketSummarizer(summary_sources, summary_backend), troubleshoot, diagnose)
    )
    app.include_router(budget_router(budget))
    app.include_router(inbox_router(runner))
    app.include_router(requirements_router(requirements))
    app.include_router(architecture_router(architecture))
    app.include_router(approvals_router(approvals, runner))
    app.include_router(checks_router(checks))
    app.include_router(audit_router(audit))
    app.include_router(token_audit_router(token_audit))
    catalog = ModelCatalog(ModelListRepo(settings.db_path), agent_cli, settings.host_timeout_s)
    app.include_router(agent_cli_router(agent_cli, catalog))
    return app


def app_from_env() -> FastAPI:
    return create_app(Settings())
