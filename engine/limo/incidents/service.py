import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, get_args
from uuid import uuid4

from limo.agents.build_model import BuildModels
from limo.agents.models import NOTE_LIMIT, Run, RunIn
from limo.agents.service import RunService
from limo.common.errors import Conflict, ExternalError, NotFound
from limo.events.bus import EventBus
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.ports import HostError, HostProject, RepoHost
from limo.incidents.actions import RETRY_STATUS, parse_action
from limo.incidents.apply import FEEDBACK, QUESTIONS, STALLED, ActionApplier, ApplyContext, to_plan
from limo.incidents.detect import SEND_BACK, trigger_for, write_bundle
from limo.incidents.digest import forced_escalation, latest_report, review_rounds
from limo.incidents.models import Incident, IncidentRow, IncidentStatus
from limo.incidents.notes import stage_note
from limo.incidents.repo import REVIEW_ROUNDS, Escalation, IncidentRepo
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.paths import WORK, incidents_dir, plan_rel, reports_dir
from limo.requirements.questions import blocking_questions
from limo.runner.models import StepResult
from limo.runner.shipping import latest_review
from limo.runner.tickets import TicketBoard, TicketRef, TicketState
from limo.vcs.git import GitError
from limo.vcs.worktrees import TicketWorkspaces

_RESOLVER_LIMIT = 3  # resolver runs on a ticket since its last plan revision or reply: a loop guard


def _latest_line(latest: Run | None) -> str:
    if latest is None:
        return "-"
    session = "session ended normally" if latest.status == "succeeded" else f"session {latest.status}"
    args = f" args {latest.args}" if latest.args else ""
    return f"{latest.agent} run{args}, {session} (error: {latest.error or '-'})"


_CHOICE = {
    "plan": "Re-plan",
    "build": "Retry build",
    "verify": "Retry verify",
    "close": "Accept as is",
    "qa": "Retry QA",
    "docs": "Retry docs",
}


def _action(incident: IncidentRow) -> dict[str, Any] | None:
    """The resolver's action stored on the incident (its suggestion, when it is waiting for a human)."""
    if not incident.action:
        return None
    try:
        value = json.loads(incident.action)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _report_lines(workspace: Path, ticket: str) -> list[str]:
    """Whether the ticket has a plan, and the latest report, digested: its result says what the stage
    achieved; the run line only says the agent session did not crash."""
    plan = plan_rel(ticket)
    if (workspace / plan).is_file():
        lines = [f"- plan: {plan}"]
    else:
        lines = [f"- plan: none ({plan} missing: never planned, so plan is the only stage that can run next)"]
    rounds = review_rounds(workspace, ticket)
    if rounds:
        lines.append(
            f"- review loop: {ticket} is built and its MR is open; reviewers commented {len(rounds)} time(s)"
            f" (newest: {rounds[-1]}). A build run with args review=<k> is a fix pass for those comments"
            " on the built code: its problems are Build problems, not plan problems."
        )
    tried = [int(p.parent.name) for p in (workspace / WORK / "qa" / ticket).glob("*/result.json")]
    if tried:
        lines.append(f"- latest QA verdict: {WORK}/qa/{ticket}/{max(tried)}/result.json (evidence beside it)")
    digest = latest_report(workspace, ticket)
    if digest is None:
        return lines
    return [*lines, f"- latest report: {digest.path}", f"- report digest: {digest.text}"]


def _host_project(project: Project) -> HostProject:
    return HostProject(name=project.name, git_url=project.git_url, kind=project.host)


def _review_files(workspace: Path, ticket: str) -> list[tuple[str, Path]]:
    """The newest review comments and the newest fix pass's answers, for the resolver to read."""
    folder = reports_dir(workspace)
    found: list[tuple[str, Path]] = []
    for name, pattern in (("newest review comments", "review"), ("newest answers", "build-review")):
        files = [(int(f.stem.rsplit("-", 1)[1]), f) for f in folder.glob(f"{ticket}-{pattern}-*.md")]
        files = [(n, f) for n, f in files if f.name == f"{ticket}-{pattern}-{n}.md"]
        if files:
            found.append((name, max(files)[1]))
    return found


ROUNDS_ACTIONS = frozenset({"retry", "fix", "reply", "rerun-ci", "ask-approval"})
_CONFIDENCE = re.compile(r"^confidence:\s*(\w+)", re.MULTILINE | re.IGNORECASE)


def _escalation_only(ticket: str, action: dict[str, Any] | None) -> dict[str, Any]:
    """A review-rounds incident only escalates; any other action becomes an escalation carrying its reason."""
    if action is not None and action.get("type") == "escalate":
        return action
    why = str((action or {}).get("why") or "").strip()
    return {
        "type": "escalate",
        "summary": why or f"The reviewer keeps asking for changes on {ticket}'s MR.",
        "ask": "Read the reviewer's last MR comment. Then merge it yourself, press Retry build, or abandon.",
    }


def _new_row(ticket: str, k: int, trigger: str, status: IncidentStatus, run_id: str | None) -> IncidentRow:
    return IncidentRow(
        id=uuid4().hex,
        ticket=ticket,
        k=k,
        trigger=trigger,
        status=status,
        run_id=run_id,
        resolver_run_id=None,
        action=None,
    )


ERROR_SHOWN = 500  # chars of a run's error in an escalation
BUILDS_SHOWN = 12  # the newest build runs listed in an incident bundle
FEEDBACK_SHOWN = 9000  # chars of the newest review report quoted in a triage bundle
DIFF_SHOWN = 8000  # chars of the MR's diff in a triage bundle
DESIGN_SHOWN = 2500  # chars of the plan's Design section in a triage bundle
# A failed job's log that says the pipeline, not the change, broke: run it again once, no model asked
INFRA = re.compile(
    r"timed? ?out|deadline exceeded|connection (reset|refused|timed out)|ECONNRESET|ETIMEDOUT"
    r"|\b50[234]\b|service unavailable|bad gateway|runner system failure|no space left on device"
    r"|rate limit|too many requests|TLS handshake|could not resolve host|temporary failure in name resolution"
    r"|job (was )?(canceled|cancelled)|stuck_or_timeout_failure|scheduler_failure|runner_unsupported",
    re.IGNORECASE,
)
JUDGE_ACTIONS = (
    "retry",
    "fix",
    "reply",
    "rerun-ci",
    "ask-approval",
)  # what the triage judge may do on its own


def _pipeline_only(review: str) -> bool:
    """The feedback is the engine's red-pipeline finding alone: no reviewer line, no conflict."""
    return "The pipeline failed" in review and "- @" not in review and "Merge conflicts" not in review


def _design(workspace: Path, ticket: str) -> str | None:
    """The plan's `## Design` section, cut short, or None."""
    plan = workspace / plan_rel(ticket)
    if not plan.is_file():
        return None
    found = re.search(r"^## Design\n(.*?)(?=^## |\Z)", plan.read_text(errors="ignore"), re.M | re.S)
    if found is None:
        return None
    text = found.group(1).strip()
    return text if len(text) <= DESIGN_SHOWN else text[:DESIGN_SHOWN].rstrip() + "\n…"


def _asked(workspace: Path, incident: IncidentRow) -> str:
    """The fix pass's questions, from the incident's bundle."""
    bundle = incidents_dir(workspace) / f"{incident.ticket}-{incident.k}.md"
    text = bundle.read_text() if bundle.is_file() else ""
    found = re.search(r"^## What the fix pass asked\n(.*?)(?=^## |^- |\Z)", text, re.M | re.S)
    return found.group(1).strip() if found else "(see the incident bundle)"


def _judged(action: dict[str, Any] | None) -> bool:
    """The triage judge decided on its own: a high-confidence action it may take (a build retry, a fix, a
    reply, the failed jobs again). Anything else (low confidence, escalate, none) goes to the resolver."""
    if action is None or action.get("confidence") != "high" or action.get("type") not in JUDGE_ACTIONS:
        return False
    return action.get("type") != "retry" or action.get("stage") == "build"


Stage = Literal["plan", "build", "verify", "close", "qa", "docs"]
STAGES: dict[str, Stage] = {s: s for s in get_args(Stage)}


@dataclass(frozen=True)
class IncidentDeps:
    repo: IncidentRepo
    runs: RunService
    board: TicketBoard
    applier: ActionApplier
    host: RepoHost
    issues: IssueRepo
    projects: ProjectRepo
    events: EventBus
    worktrees: TicketWorkspaces | None = None  # resolver checkouts catch up with the default branch first
    build_models: BuildModels | None = None  # the ticket's build model and the plan's picks, for the bundle
    triage: bool = False  # new MR feedback goes to the resolver before any fix pass
    triage_on: Callable[[], bool] | None = None  # the Settings switch, read live (overrides `triage`)
    host_view: Callable[[Project, str], list[str]] | None = None  # the ticket's MR as the host shows it now


class IncidentService:
    def __init__(self, deps: IncidentDeps, timeout_s: float) -> None:
        self._repo = deps.repo
        self._runs = deps.runs
        self._board = deps.board
        self._applier = deps.applier
        self._host = deps.host
        self._issues = deps.issues
        self._projects = deps.projects
        self._events = deps.events
        self._worktrees = deps.worktrees
        self._build_models = deps.build_models
        self._triage_default = deps.triage
        self._triage_on = deps.triage_on
        self._host_view = deps.host_view
        self._timeout_s = timeout_s

    def _build_lines(self, project: Project, ticket: str) -> list[str]:
        """How the ticket's builds went (model, outcome, cost, each run) and the model its next build runs
        with: the evidence for the resolver to move the build model up or down."""
        lines: list[str] = []
        if self._build_models is not None:
            now = self._build_models.resolve(project, ticket)
            why = f": {now.reason}" if now.reason else ""
            lines.append(f"- build model now: {now.model} (picked by {now.source}{why})")
            tiers = ", ".join(f"{k} {v}" for k, v in self._build_models.tiers().items())
            lines.append(f"- build models by complexity: {tiers}")
        builds = [r for r in self._runs.runs_for_ticket(project.id, ticket) if r.agent == "build"]
        if builds:
            lines.append("- build runs (oldest first):")
            for r in sorted(builds, key=lambda r: r.created_at)[-BUILDS_SHOWN:]:
                error = f" · error: {r.error.splitlines()[0][:200]}" if r.error else ""
                ended = f" → {r.end_status}" if r.end_status else ""
                lines.append(
                    f"  - {r.created_at[:16]} {r.model} {r.args or 'build'} · {r.status}{ended}"
                    f" · ${r.cost or '0'}{error}"
                )
        return lines

    def _branch_lines(self, project: Project, ticket: str) -> list[str]:
        """Bring the ticket's checkout (where the resolver reads code) up to the default branch, as before
        a stage, and say how it stands: a resolver on a stale checkout doubts replies about merged code."""
        if self._worktrees is None:
            return []
        try:
            self._worktrees.catch_up(project, ticket)
            line = self._worktrees.freshness(project, ticket)
        except GitError:
            return ["- branch: could not be updated (git failed); code merged since may be missing"]
        return [] if line is None else [f"- branch: {line}"]

    def sweep_timeouts(self, project: Project) -> int:
        cutoff = datetime.now(UTC) - timedelta(seconds=self._timeout_s)
        return self._runs.fail_timed_out(project.id, cutoff.isoformat())

    def open_tickets(self, project_id: str) -> set[str]:
        return self._repo.blocking_tickets(project_id)

    def close_for_ticket(self, project_id: str, ticket: str, why: str) -> None:
        """A human acted on the ticket outside the Inbox (feedback sent to Build): its open incidents and
        escalations close, so the ticket moves on."""
        for row in self._repo.list(project_id):
            if row.ticket == ticket and row.status in ("open", "needs_human"):
                self._repo.close(row.id, "resolved", json.dumps({"type": "human", "why": why}))

    def close_finished(self, project_id: str, tickets: set[str]) -> None:
        """Close every incident still open or waiting on these (finished) tickets."""
        why = json.dumps({"type": "dismiss", "why": "the ticket finished (merged or abandoned)"})
        for row in self._repo.list(project_id):
            if row.ticket in tickets and row.status in ("open", "needs_human"):
                self._repo.close(row.id, "resolved", why)

    def escalations(self) -> list[Escalation]:
        return self._repo.escalations()

    def exists(self, incident_id: str) -> bool:
        return self._repo.get(incident_id) is not None

    def handle(
        self, project: Project, states: list[TicketState], exempt: frozenset[str] = frozenset()
    ) -> StepResult | None:
        """Apply finished resolver runs, follow up human replies, else open the next incident; `exempt`
        tickets are not stuck however their last run ended (a review moved them on: a fix pass is due)."""
        outcome = (
            self.apply_finished(project) or self._rerun_interrupted(project) or self._resolver_due(project)
        )
        if outcome is not None:
            return outcome
        replied = self._repo.replied(project.id)
        if replied:
            return self._follow_up(project, states, replied[0])
        return self._open_next(project, [s for s in states if s.id not in exempt])

    def apply_finished(self, project: Project) -> StepResult | None:
        """Apply the action of a finished resolver run, if any (escalate puts the ticket in the inbox)."""
        for incident in self._repo.open_for(project.id):
            if incident.resolver_run_id is None:
                continue
            run = self._runs.get(incident.resolver_run_id)
            if run.status in ("succeeded", "failed"):
                if run.agent == "triage":
                    return self._judge_done(project, incident, run)
                return self._apply(project, incident, run)
        return None

    def _rerun_interrupted(self, project: Project) -> StepResult | None:
        """An engine restart interrupted a resolver run: its incident would stay open (holding the ticket)
        forever, as only finished runs are applied. The same incident gets a new resolver run (from step only:
        settle starts no run); the loop guard counts incidents, so this is not another attempt."""
        for incident in self._repo.open_for(project.id):
            if incident.resolver_run_id is None:
                continue
            run = self._runs.get(incident.resolver_run_id)
            if run.status == "interrupted":
                if run.agent == "triage":
                    return self._start_judge(project, incident)
                return self._start_resolver(project, incident)
        return None

    def _apply(self, project: Project, incident: IncidentRow, run: Run) -> StepResult:
        failed = run.status == "failed"
        output = f"resolver run failed: {run.error}" if failed else (run.output or "")
        report = reports_dir(Path(project.workspace)) / f"{incident.ticket}-resolve-{incident.k}.md"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(output + "\n")
        action = None if failed else parse_action(run.output)
        if incident.trigger == REVIEW_ROUNDS:  # the resolver settles it when sure, once in a row; else you
            action = self._rounds_action(project, incident, action, run.output or "")
        if incident.trigger == FEEDBACK and action is None:  # no decision: the fix pass runs as it came
            self._repo.close(incident.id, "resolved", json.dumps({"type": "fallback"}))
            return StepResult(run=None, reason="resolved")
        if incident.trigger == QUESTIONS and action is None:  # nothing lost: a person gets the questions
            asked = _asked(Path(project.workspace), incident)
            action = {
                "type": "escalate",
                "summary": "The fix pass left questions the resolver could not answer:\n" + asked,
                "ask": "Answer them on the MR, or press Retry build with the answer.",
            }
        if incident.trigger == FEEDBACK and action is not None:
            action = self._with_model_rule(project, incident.ticket, action)
        failure = self._failure(incident, run) if failed else None
        status = self._applier.apply(ApplyContext(project, incident), action, failure)
        text = None if action is None else json.dumps(action, sort_keys=True)
        self._repo.close(incident.id, status, text)
        return StepResult(run=None, reason=status)

    def _rounds_action(
        self, project: Project, incident: IncidentRow, action: dict[str, Any] | None, output: str
    ) -> dict[str, Any]:
        """At the review round limit the resolver acts on its own when its confidence is high and the action
        is one an agent can carry (a build retry or fix pass for code left, a reply on the MR, the failed jobs
        again): another round limit of rounds follows. Not twice in a row: when it settled the ticket's last
        cap itself, this one goes to a person (a reviewer moving the goalposts never loops for ever)."""
        if action is None or action.get("type") == "escalate":
            return _escalation_only(incident.ticket, action)
        kind, sure = action.get("type"), _CONFIDENCE.search(output)
        allowed = kind in ROUNDS_ACTIONS and (kind != "retry" or action.get("stage") == "build")
        if allowed and sure is not None and sure.group(1).lower() == "high":
            if not self._settled_last_cap(project, incident):
                return action
        return _escalation_only(incident.ticket, action)

    def _settled_last_cap(self, project: Project, incident: IncidentRow) -> bool:
        """Whether the resolver (not a person) settled the ticket's previous round-limit incident."""
        earlier = [
            r
            for r in self._repo.list(project.id)
            if r.ticket == incident.ticket and r.trigger == REVIEW_ROUNDS and r.k < incident.k
        ]
        if not earlier:
            return False
        last = max(earlier, key=lambda r: r.k)
        kind = json.loads(last.action).get("type") if last.action else None
        return last.status == "resolved" and not last.human_input and kind in ROUNDS_ACTIONS

    def _failure(self, incident: IncidentRow, resolver: Run) -> str:
        """The real errors behind a failed resolver: the stage run's (the ticket's problem) and its own."""
        lines = []
        stage = self._stage_run(incident)
        if stage is not None and stage.status == "failed":
            lines.append(f"- {stage.agent} run failed: {(stage.error or 'no error recorded')[:ERROR_SHOWN]}")
        lines.append(f"- resolver run failed: {(resolver.error or 'no error recorded')[:ERROR_SHOWN]}")
        return "\n".join(lines)

    def _stage_run(self, incident: IncidentRow) -> Run | None:
        if incident.run_id is None:
            return None
        try:
            return self._runs.get(incident.run_id)
        except NotFound:
            return None

    def retry_stage(self, incident: IncidentRow) -> Stage | None:
        """The stage an escalated ticket can run again: the stage of the run that went wrong."""
        stage = self._stage_run(incident)
        return None if stage is None else STAGES.get(stage.agent)

    def choices(self, incident: IncidentRow) -> list[Stage]:
        """The stages a human can send an escalated ticket to from the Inbox: after a verify send-back
        re-plan, retry build or accept as is (close); otherwise the stage that went wrong."""
        if incident.trigger == SEND_BACK:
            return ["plan", "build", "close"]
        if to_plan(_action(incident)):  # the resolver suggested sending it back to Plan
            return ["plan", "build"]
        stage = self.retry_stage(incident)
        return [] if stage is None else [stage]

    def retry(self, incident_id: str, chosen: Stage | None = None) -> str:
        """Retry stage from the Inbox: the ticket goes back to the chosen (default: the failed) stage's
        input status and the escalation closes, with no resolver run (for setup errors: a wrong model, a
        missing tool; after a verify send-back: Re-plan, Retry build, Accept as is)."""
        match = next((e for e in self._repo.escalations() if e.row.id == incident_id), None)
        if match is None:
            raise NotFound("hold_not_found", f"escalation {incident_id} not found or already answered")
        row, name = match.row, match.project
        project = self._projects.get_by_name(name)
        options = self.choices(row)
        stage = chosen if chosen is not None else next(iter(options), None)
        if project is None or stage is None or stage not in options:
            raise Conflict("no_stage_to_retry", f"no stage of {row.ticket} to retry")
        suggested = _action(row)
        if (
            stage == "plan"
            and to_plan(suggested)
            and self._applier.approve(ApplyContext(project, row), suggested)
        ):
            done: dict[str, Any] = {**(suggested or {}), "by": "human"}  # a replan's fix stays for Plan
        else:
            ref = TicketRef(Path(project.workspace), project.name, row.ticket)
            reason = f"You chose {_CHOICE[stage]} in the Inbox"
            self._board.set_status(ref, RETRY_STATUS[stage], reason, row.resolver_run_id)
            done = {"type": "retry", "stage": stage, "by": "human"}
        self._repo.close(row.id, "resolved", json.dumps(done))
        return name

    def _record(self, project: Project, row: IncidentRow) -> bool:
        """Add the incident; False when another engine opened it first (nothing more to do for it)."""
        if not self._repo.add(project.id, row):
            return False
        payload: dict[str, object] = {
            "incident_id": row.id,
            "ticket": row.ticket,
            "trigger": row.trigger,
        }
        self._events.publish("incident.opened", project.id, payload)
        return True

    def _follow_up(self, project: Project, states: list[TicketState], incident: IncidentRow) -> StepResult:
        self._repo.close(incident.id, "resolved", incident.action)
        state = next((s for s in states if s.id == incident.ticket), None)
        status = state.status if state is not None else "-"
        latest = self._runs.latest_for_ticket(project.id, incident.ticket)
        k = self._repo.next_k(project.id, incident.ticket)
        lines = [
            f"# Incident {incident.ticket} #{k}",
            "- trigger: human-reply",
            f"- ticket status: {status}",
            f"- latest run: {_latest_line(latest)}",
            f"- human reply: {incident.reply}",
        ]
        workspace = Path(project.workspace)
        lines += _report_lines(workspace, incident.ticket) + self._branch_lines(project, incident.ticket)
        lines += self._build_lines(project, incident.ticket)
        write_bundle(workspace, incident.ticket, k, lines)
        row = IncidentRow(
            id=uuid4().hex,
            ticket=incident.ticket,
            k=k,
            trigger="human-reply",
            status="open",
            run_id=incident.run_id,
            resolver_run_id=None,
            action=None,
            human_input=True,
        )
        self._record(project, row)
        return self._start_resolver(project, row)

    def ask(self, project: Project, state: TicketState, text: str) -> StepResult:
        """A human asks the resolver about a ticket directly (Ask the resolver, any time): the ticket's open
        incidents close and a resolver run starts with the request as human input, so it acts on it as a
        human-directed action."""
        self.close_for_ticket(project.id, state.id, "a new request to the resolver")
        latest = self._runs.latest_for_ticket(project.id, state.id)
        k = self._repo.next_k(project.id, state.id)
        lines = [
            f"# Incident {state.id} #{k}",
            "- trigger: human-request",
            f"- ticket status: {state.status} (build tries: {state.build_tries})",
            f"- latest run: {_latest_line(latest)}",
            f"- human request: {text}",
        ]
        workspace = Path(project.workspace)
        lines += _report_lines(workspace, state.id) + self._branch_lines(project, state.id)
        lines += self._build_lines(project, state.id)
        write_bundle(workspace, state.id, k, lines)
        row = replace(
            _new_row(state.id, k, "human-request", "open", latest.id if latest else None), human_input=True
        )
        self._record(project, row)
        return self._start_resolver(project, row)

    def consume_note(self, project: Project, ticket: str, agent: str) -> str | None:
        """The note an applied action left for the ticket's next `agent` run, once: a replan's `fix` for
        Plan, a `retry` build's `note` for Build (an extra change the resolver or a human allowed), each
        followed by why, the evidence, what the human asked and where the diagnosis is (`stage_note`)."""
        pending = self._repo.pending_note(project.id, ticket)
        if pending is None:
            return None
        incident_id, action = pending
        if action.get("type") == "retry" and action.get("stage") == "build":
            key = "note" if agent == "build" else None
        else:
            key = "fix" if agent == "plan" else None
        if key is None:
            return None
        self._repo.clear_notes(project.id, ticket)  # older notes are out of date: never sent later
        if not action.get(key):
            return None  # a retry with no note: its run has started, the decision is carried out
        row = self._repo.get(incident_id)
        return (
            str(action[key])
            if row is None
            else stage_note(Path(project.workspace), row, action, str(action[key]))
        )

    def answer(self, incident_id: str, response: str) -> str:
        if self._repo.get(incident_id) is None:
            raise NotFound("hold_not_found", f"hold {incident_id} not found")
        match = next((e for e in self._repo.escalations() if e.row.id == incident_id), None)
        if match is None:
            raise Conflict("hold_cleared", f"escalation {incident_id} already answered")
        row, name = match.row, match.project
        if self._projects.get_by_name(name) is None:
            raise NotFound("project_not_found", f"project {name} not found")
        self._repo.set_reply(row.id, response, None)  # answered in the Inbox only; nothing goes to the issue
        return name

    def _open_next(self, project: Project, states: list[TicketState]) -> StepResult | None:
        blocked = self._repo.blocking_tickets(project.id)
        questions = blocking_questions(Path(project.workspace))
        for state in states:
            if state.id in blocked:
                continue
            latest = self._runs.latest_for_ticket(project.id, state.id)
            found = trigger_for(state, latest, questions)
            if found is None or self._repo.exists_for_run(project.id, state.id, found[0], found[1]):
                continue
            return self._open(project, state, latest, found)
        return None

    def _open(
        self,
        project: Project,
        state: TicketState,
        latest: Run | None,
        found: tuple[str, str | None],
    ) -> StepResult:
        trigger, run_id = found
        k = self._repo.next_k(project.id, state.id)
        lines = [
            f"# Incident {state.id} #{k}",
            f"- trigger: {trigger}",
            f"- ticket status: {state.status} (build tries: {state.build_tries})",
            f"- latest run: {_latest_line(latest)}",
        ]
        workspace = Path(project.workspace)
        lines += _report_lines(workspace, state.id) + self._branch_lines(project, state.id)
        lines += self._build_lines(project, state.id)
        write_bundle(workspace, state.id, k, lines)
        since = self._runs.last_plan_at(project.id, state.id)
        attempts = self._repo.resolver_count(project.id, state.id, since)
        stuck = attempts >= _RESOLVER_LIMIT
        row = _new_row(state.id, k, trigger, "needs_human" if stuck else "open", run_id)
        if not self._record(project, row):
            return StepResult(run=None, reason="resolving")  # another engine opened it
        if stuck:
            summary, ask = forced_escalation(workspace, state.id, trigger, state.status, attempts)
            return self._escalate(project, row, summary, ask)
        return self._start_resolver(project, row)

    def _escalate(self, project: Project, row: IncidentRow, summary: str, ask: str) -> StepResult:
        """Label + comment the ticket's issue with the ask; the ticket waits in the Inbox."""
        try:
            self._applier.escalate(ApplyContext(project, row), summary, ask)
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        return StepResult(run=None, reason="needs_human")

    def escalate_ticket(self, project: Project, ticket: str, run_id: str, summary: str) -> StepResult:
        """Open a `limits` incident as needs_human and escalate it (a reject at the attempt limit)."""
        k = self._repo.next_k(project.id, ticket)
        lines = [
            f"# Incident {ticket} #{k}",
            "- trigger: limits",
            "- ticket status: awaiting_approval",
            f"- held run: {run_id}",
            f"- reject: {summary}",
        ]
        write_bundle(Path(project.workspace), ticket, k, lines)
        row = _new_row(ticket, k, "limits", "needs_human", run_id)
        if not self._record(project, row):
            return StepResult(run=None, reason="resolving")  # another engine opened it
        ask = f"{ticket} was rejected at its attempt limit. Retry the stage with a fix, replan, or abandon?"
        return self._escalate(project, row, summary, ask)

    def escalate_reviews(self, project: Project, ticket: str, rounds: int) -> None:
        """Too many MR review rounds: a `review-rounds` incident. The next step starts the resolver: sure of
        what is left and that an agent can do it, it acts (a fix pass, a reply on the MR, the failed jobs
        again); else it tells the person in plain words what is left and what to do. The newest comments wait
        in the review report; Retry build sends them to a fix pass."""
        k = self._repo.next_k(project.id, ticket)
        latest = self._runs.latest_for_ticket(project.id, ticket)
        workspace = Path(project.workspace)
        lines = [f"# Incident {ticket} #{k}", "- trigger: review-rounds", f"- review rounds: {rounds}"]
        lines += [f"- {name}: work/reports/{f.name}" for name, f in _review_files(workspace, ticket)]
        write_bundle(workspace, ticket, k, lines)
        self._record(project, _new_row(ticket, k, REVIEW_ROUNDS, "open", latest.id if latest else None))

    def _resolver_due(self, project: Project) -> StepResult | None:
        """Start the resolver for a review-rounds incident or a triage without one yet (from step: one run
        at a time)."""
        for row in self._repo.open_for(project.id):
            if row.trigger == FEEDBACK and row.resolver_run_id is None:
                return self._start_judge(project, row)
            if row.trigger in (REVIEW_ROUNDS, QUESTIONS, STALLED) and row.resolver_run_id is None:
                return self._start_resolver(project, row)
        return None

    def _start_judge(self, project: Project, row: IncidentRow) -> StepResult:
        """The triage judge (a light model, no tools): the bundle is its whole input, so one call decides."""
        bundle = incidents_dir(Path(project.workspace)) / f"{row.ticket}-{row.k}.md"
        text = bundle.read_text() if bundle.is_file() else f"# Incident {row.ticket} #{row.k}"
        cut = NOTE_LIMIT - 200
        note = text if len(text) <= cut else text[:cut].rstrip() + "\n… (cut)"
        run = self._runs.start(
            project.name, RunIn(agent="triage", ticket=row.ticket, args=f"incident={row.k}", note=note)
        )
        self._repo.set_resolver_run(row.id, run.id)
        return StepResult(run=run, reason="resolving")

    def _judge_done(self, project: Project, incident: IncidentRow, run: Run) -> StepResult:
        """The judge's decision: applied when it is confident and may act alone; otherwise the resolver (the
        high model, with tools) takes the same incident."""
        action = None if run.status == "failed" else parse_action(run.output)
        if action is not None and _judged(action):
            action = self._with_model_rule(project, incident.ticket, action)
            if self._applier.try_apply(ApplyContext(project, incident, by="Triage"), action):
                self._repo.close(
                    incident.id, "resolved", json.dumps({**action, "by": "triage"}, sort_keys=True)
                )
                return StepResult(run=None, reason="resolved")
        return self._start_resolver(project, incident)

    def _with_model_rule(self, project: Project, ticket: str, action: dict[str, Any]) -> dict[str, Any]:
        """Rule, no model: when the action builds next with no model named and the ticket's last build pass
        stalled on the model it would build with again, the next tier up (the plan's low → medium → high)."""
        builds_next = action.get("type") == "fix" or (
            action.get("type") == "retry" and action.get("stage") == "build"
        )
        if not builds_next or action.get("model") or self._build_models is None:
            return action
        now = self._build_models.resolve(project, ticket).model
        tiers = list(self._build_models.tiers().values())
        builds = sorted(
            (r for r in self._runs.runs_for_ticket(project.id, ticket) if r.agent == "build"),
            key=lambda r: r.created_at,
        )
        last = builds[-1] if builds else None
        if last is None or last.model != now or now not in tiers or tiers.index(now) == len(tiers) - 1:
            return action
        stalled = last.status in ("failed", "interrupted") or (
            last.status == "succeeded"
            and last.end_status is not None
            and last.end_status == last.ticket_status
        )
        if not stalled:
            return action
        up = tiers[tiers.index(now) + 1]
        why = str(action.get("why") or "").strip()
        return {
            **action,
            "model": up,
            "why": f"{why} · model up: the last pass on {now} stalled".lstrip(" ·"),
        }

    def triage(self, project: Project, ticket: str) -> bool:
        """New MR feedback (reviewer comments or a red pipeline) reached the ticket: before any fix pass it is
        triaged, cheapest first: a rule (an infra failure in the job log: the failed jobs again), else the
        triage judge (a light model, one call, no tools), else the resolver (the high model) when the judge is
        not confident. The decision: a fix pass with a note, an answer on the MR, the failed jobs again, a
        person; and the model the next build runs with. The incident holds the ticket meanwhile. False when
        triage is off."""
        if not self._triage():
            return False
        for row in self._repo.list(project.id):  # a newer round supersedes a triage still waiting
            if row.ticket == ticket and row.trigger == FEEDBACK and row.status == "open":
                self._repo.close(row.id, "resolved", json.dumps({"type": "superseded"}))
        workspace = Path(project.workspace)
        latest = self._runs.latest_for_ticket(project.id, ticket)
        k = self._repo.next_k(project.id, ticket)
        review = latest_review(workspace, ticket)
        lines = [
            f"# Incident {ticket} #{k}",
            f"- trigger: {FEEDBACK}",
            "- ticket status: planned (a fix pass is due; it waits for your decision)",
        ]
        if review is not None:
            text = review[1].strip()
            shown = text if len(text) <= FEEDBACK_SHOWN else text[:FEEDBACK_SHOWN].rstrip() + "\n…"
            lines += [f"- feedback: work/reports/{ticket}-review-{review[0]}.md", "", shown, ""]
        lines += _report_lines(workspace, ticket) + self._branch_lines(project, ticket)
        lines += self._build_lines(project, ticket) + self._change_lines(project, ticket)
        write_bundle(workspace, ticket, k, lines)
        row = _new_row(ticket, k, FEEDBACK, "open", latest.id if latest else None)
        if self._record(project, row) and review is not None:
            self._infra_rerun(project, row, review[1])  # else the next step starts the judge
        return True

    def _triage(self) -> bool:
        return self._triage_on() if self._triage_on is not None else self._triage_default

    def stalled(self, project: Project, ticket: str, history: list[str], person: bool) -> tuple[bool, str]:
        """The ticket's MR had nothing new for checks in a row: the resolver reads its history (the merge log,
        the MR on the host now, the reviews and builds) and acts; with `person` (it had its tries on this
        state) the ticket goes to the Inbox at once. Not while a stalled incident of it is still open.
        Returns (handed, what happened or why not)."""
        blocked = self.stall_block(project, ticket)
        if blocked:
            return False, blocked
        workspace = Path(project.workspace)
        latest = self._runs.latest_for_ticket(project.id, ticket)
        k = self._repo.next_k(project.id, ticket)
        lines = [
            f"# Incident {ticket} #{k}",
            f"- trigger: {STALLED}",
            "- ticket status: review (its MR had nothing new for checks in a row)",
            "",
            "## The merge log, newest first",
            *history,
            "",
        ]
        lines += _report_lines(workspace, ticket) + self._build_lines(project, ticket)
        if self._host_view is not None:
            lines += ["", "## The MR on the code host now", *self._host_view(project, ticket)]
        write_bundle(workspace, ticket, k, lines)
        if not person:
            row = _new_row(ticket, k, STALLED, "open", latest.id if latest else None)
            if not self._record(project, row):
                return False, f"incident #{k} exists already (another engine opened it first)"
            return True, f"incident #{k}; the resolver starts on the next runner step"
        row = _new_row(ticket, k, STALLED, "needs_human", latest.id if latest else None)
        if not self._record(project, row):
            return False, f"incident #{k} exists already (another engine opened it first)"
        summary = "Its MR has not moved, and the resolver's tries did not move it."
        self._escalate(
            project, row, summary, "Look at the MR: merge it, answer the reviewer, or press Retry build."
        )
        return True, f"incident #{k} in the Inbox"

    def stall_block(self, project: Project, ticket: str) -> str:
        """Why a stalled MR of the ticket cannot be handed to the resolver now; '' when it can."""
        if not self._triage():
            return "triage is off (Settings › Agents › Triage)"
        for r in self._repo.open_for(project.id):
            if r.ticket == ticket and r.trigger == STALLED:
                return self._open_note(r)
        return ""

    def _open_note(self, row: IncidentRow) -> str:
        """Why a stalled MR is not handed over again: its incident is still open, and where it stands."""
        head = f"stalled incident #{row.k} is still open"
        if row.status == "needs_human":
            return f"{head}, in the Inbox for a person"
        if row.resolver_run_id is None:
            return f"{head}; its resolver run has not started (the runner is off or busy with another run)"
        run = self._runs.get(row.resolver_run_id)
        name = f"its resolver run {row.resolver_run_id[:8]}"
        if run is None:
            return f"{head}; {name} is not found"
        if run.status in ("queued", "running"):
            return f"{head}; {name} is {run.status}"
        return f"{head}; {name} ended ({run.status}): the next runner step applies it"

    def questions(self, project: Project, ticket: str, items: list[str]) -> bool:
        """A fix pass ended with ❓ items (what it could not find out or decide). The resolver takes them
        before any person: it answers what an agent can (a CI log, a fact in the repo) with a fix pass, closes
        what needs nothing, and escalates only the rest. Its bundle has the MR as the host shows it now (every
        failed job's failures). False when triage is off: the items become Inbox to-dos."""
        if not self._triage():
            return False
        workspace = Path(project.workspace)
        latest = self._runs.latest_for_ticket(project.id, ticket)
        k = self._repo.next_k(project.id, ticket)
        lines = [
            f"# Incident {ticket} #{k}",
            f"- trigger: {QUESTIONS}",
            "- ticket status: review (the fix pass was pushed; these were left open)",
            "",
            "## What the fix pass asked",
            *[f"{n}. {q}" for n, q in enumerate(items, 1)],
            "",
        ]
        lines += _report_lines(workspace, ticket) + self._branch_lines(project, ticket)
        lines += self._build_lines(project, ticket)
        if self._host_view is not None:
            lines += ["", "## The MR on the code host now", *self._host_view(project, ticket)]
        write_bundle(workspace, ticket, k, lines)
        return self._record(project, _new_row(ticket, k, QUESTIONS, "open", latest.id if latest else None))

    def _change_lines(self, project: Project, ticket: str) -> list[str]:
        """The plan's Design and what the MR changes (commits, files, diff, cut short): so a judge decides
        without reading files."""
        lines: list[str] = []
        design = _design(Path(project.workspace), ticket)
        if design:
            lines += ["", "## The plan's Design", "", design]
        if self._worktrees is not None:
            try:
                digest = self._worktrees.digest(project, ticket, DIFF_SHOWN)
            except GitError:
                digest = None
            if digest:
                lines += ["", "## What the MR changes", "", digest]
        return lines

    def _infra_rerun(self, project: Project, row: IncidentRow, review: str) -> bool:
        """Rule, no model: a red pipeline alone whose job log names an infra failure (a timeout, a network
        or runner error) runs its failed jobs again once. False when the rule does not apply or the jobs
        could not run again (the judge decides then)."""
        if not _pipeline_only(review):
            return False
        found = INFRA.search(review)
        if found is None:
            return False
        action = {
            "type": "rerun-ci",
            "why": f"the job log says {found.group(0)!r}: the pipeline, not the change",
        }
        if not self._applier.try_apply(ApplyContext(project, row, by="A rule"), action):
            return False
        self._repo.close(row.id, "resolved", json.dumps({**action, "by": "rule"}))
        return True

    def _start_resolver(self, project: Project, row: IncidentRow) -> StepResult:
        run = self._runs.start(
            project.name,
            RunIn(
                agent="resolver",
                ticket=row.ticket,
                args=f"incident={row.k} feedback" if row.trigger == FEEDBACK else f"incident={row.k}",
            ),
        )
        self._repo.set_resolver_run(row.id, run.id)
        return StepResult(run=run, reason="resolving")

    def list(self, project: Project) -> list[Incident]:
        return [
            Incident(
                id=row.id,
                ticket=row.ticket,
                k=row.k,
                trigger=row.trigger,
                status=row.status,
                action=row.action,
                run_id=row.run_id,
                human_input=row.human_input,
            )
            for row in self._repo.list(project.id)
        ]
