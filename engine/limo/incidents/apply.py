import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from limo.common.errors import Conflict, ExternalError
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.ports import HostError, HostProject, RepoHost
from limo.incidents.actions import RETRY_STATUS
from limo.incidents.models import IncidentRow
from limo.incidents.notes import stage_note
from limo.incidents.repo import REVIEW_ROUNDS, IncidentRepo
from limo.projects.models import Project
from limo.requirements.paths import reports_dir
from limo.requirements.questions import answer_anywhere
from limo.runner.tickets import TicketBoard, TicketRef

QUESTION_ID = re.compile(r"^Q-\d+$")


@dataclass(frozen=True)
class ApplyContext:
    project: Project
    incident: IncidentRow
    approved: bool = False  # a human approved the resolver's suggestion in the Inbox
    by: str | None = None  # who decided, when not the resolver: "Triage", "A rule"


def to_plan(action: dict[str, Any] | None) -> bool:
    """The action sends the ticket back to Plan (status todo): a re-plan, a retitle, or a retry of plan."""
    if action is None:
        return False
    kind = action.get("type")
    return kind in ("replan", "edit-ticket") or (kind == "retry" and action.get("stage") == "plan")


def _why(action: dict[str, Any]) -> str:
    """The resolver's one-line reason (`why`, else its `source`), for the ticket's history."""
    text = str(action.get("why") or action.get("source") or "").strip()
    return text.splitlines()[0][:200] if text else ""


def _line(value: Any, limit: int) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= limit and "\n" not in value


def _lines(value: Any, limit: int, max_lines: int) -> bool:
    """Non-empty text of at most `limit` chars and `max_lines` lines (resolver prompt: fix ≤ 3 lines)."""
    if not isinstance(value, str):
        return False
    return 1 <= len(value.strip()) <= limit and len(value.splitlines()) <= max_lines


# Sends a note to a Build fix pass on the ticket's open MR (ShippingService.add_review); raises Conflict
# when the ticket has no open MR.
SendFix = Callable[[Project, str, str], None]
# Drops the ticket's uncommitted code so the next build starts from the branch (TicketWorkspaces.reset).
ResetCode = Callable[[Project, str], None]
# Answers the newest MR feedback with no code change, the ticket back in review (ShippingService.reply);
# raises Conflict when no feedback waits.
Reply = Callable[[Project, str, str], None]
# Runs the MR's failed pipeline jobs again (ShippingService.rerun_ci); False when there is none to run.
RerunCi = Callable[[Project, str], bool]
# Sets the ticket's build model for its next build runs, with the resolver's reason (BuildModels.set).
SetModel = Callable[[Project, str, str, str], object]
# The model ids a build may run with (Settings' model list).
ModelIds = Callable[[], list[str]]


@dataclass(frozen=True)
class TicketHands:
    """What the resolver's actions may do to a ticket's code, MR and build model beyond its status."""

    send_fix: SendFix | None = None
    reset_code: ResetCode | None = None
    reply: Reply | None = None
    stall_wait: Callable[[Project, str, int], bool] | None = None  # no stall hand-over for n minutes
    ask_approval: Callable[[Project, str, str | None], bool] | None = (
        None  # "@reviewer review and approve" (or the handle the reviewer named), back to review
    )
    rerun_ci: RerunCi | None = None
    set_model: SetModel | None = None
    model_ids: ModelIds | None = None


_HANDLE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}")  # a host login or bot handle, no "@"
FEEDBACK = "feedback"  # the trigger of a triage: new MR feedback the resolver reads before any fix pass
STALLED = "stalled"  # an MR with nothing new for checks in a row: the resolver looks before any person
QUESTIONS = "questions"  # a fix pass's ❓ items: the resolver answers what an agent can before any person


REPLAN_LIMIT = (
    3  # re-plans of one ticket on the resolver's own judgment (a loop guard); a human's are not counted
)


class ActionApplier:
    def __init__(
        self,
        board: TicketBoard,
        host: RepoHost,
        issues: IssueRepo,
        repo: IncidentRepo,
        hands: TicketHands | None = None,
    ) -> None:
        self._board = board
        self._host = host
        self._issues = issues
        self._repo = repo
        self._hands = hands or TicketHands()
        self._send_fix = self._hands.send_fix
        self._reset_code = self._hands.reset_code

    def apply(
        self, ctx: ApplyContext, action: dict[str, Any] | None, failure: str | None = None
    ) -> Literal["resolved", "needs_human"]:
        """`failure`: what went wrong when the resolver run itself failed (its error and the stage run's)."""
        try:
            if self._handle(ctx, action):
                return "resolved"
            if action is not None and action.get("type") == "escalate":
                summary, ask = str(action.get("summary", "")), str(action.get("ask", ""))
            else:
                reason = (
                    "resolver run failed"
                    if failure is not None
                    else ("invalid action" if action is None else "action could not be applied")
                )
                summary = f"Resolver could not act ({reason})"
                if failure:
                    summary += f"\n\n{failure}"
                ask = f"What should Limo do with {ctx.incident.ticket}?"
            self.escalate(ctx, summary, ask)
            return "needs_human"
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e

    def approve(self, ctx: ApplyContext, action: dict[str, Any] | None) -> bool:
        """Apply a suggestion a human approved (Re-plan in the Inbox); False if it cannot be applied."""
        try:
            return self._handle(replace(ctx, approved=True), action)
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e

    def try_apply(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """Apply an action decided outside a resolver run (a rule, or the triage judge); False when it cannot
        be applied, and nothing else happens (the caller hands the incident on)."""
        try:
            return self._handle(ctx, action)
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e

    def _who(self, ctx: ApplyContext) -> str:
        if ctx.by:
            return ctx.by
        return "You approved the resolver's suggestion" if ctx.approved else "Resolver"

    def _handle(self, ctx: ApplyContext, action: dict[str, Any] | None) -> bool:
        if action is None:
            return False
        handlers = {
            "retry": self._retry,
            "answer": self._answer,
            "edit-ticket": self._edit_ticket,
            "replan": self._replan,
            "fix": self._fix,
            "reply": self._reply,
            "rerun-ci": self._rerun_ci,
            "dismiss": self._dismiss,
            "ask-approval": self._ask_approval,
        }
        kind = action.get("type")
        handler = handlers.get(kind) if isinstance(kind, str) else None
        if handler is None or not self._model_ok(action):
            return False
        if not handler(ctx, action):
            return False
        self._set_model(ctx, action)
        return True

    def _builds_next(self, action: dict[str, Any]) -> bool:
        """The action has Build run next: a retry of build or a fix pass."""
        kind = action.get("type")
        return kind == "fix" or (kind == "retry" and action.get("stage") == "build")

    def _model_ok(self, action: dict[str, Any]) -> bool:
        """A `model` is only for an action that builds next, and must be one the build can run with."""
        model = action.get("model")
        if model is None:
            return True
        if not self._builds_next(action) or not _line(model, 100) or self._hands.set_model is None:
            return False
        known = self._hands.model_ids() if self._hands.model_ids is not None else []
        return not known or model in known

    def _set_model(self, ctx: ApplyContext, action: dict[str, Any]) -> None:
        """The resolver's pick of the build model (up or down), for the ticket's next build runs; it may
        replace a human's pick (the latest pick wins, and it is shown with its reason)."""
        model = action.get("model")
        if model is None or self._hands.set_model is None:
            return
        reason = _why(action) or "picked by the resolver"
        self._hands.set_model(ctx.project, ctx.incident.ticket, str(model), reason)

    def _ref(self, ctx: ApplyContext) -> TicketRef:
        return TicketRef(Path(ctx.project.workspace), ctx.project.name, ctx.incident.ticket)

    def _host_project(self, ctx: ApplyContext) -> HostProject:
        return HostProject(name=ctx.project.name, git_url=ctx.project.git_url, kind=ctx.project.host)

    def _retry(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        stage = action.get("stage")
        if not isinstance(stage, str) or stage not in RETRY_STATUS:
            return False
        note, fresh = action.get("note"), action.get("fresh") is True
        if (note is not None or fresh) and stage != "build":
            return False  # a note and a fresh start are for Build only
        if note is not None and not _lines(note, 4000, 20):
            return False
        why = _why(action)
        reason = f"{self._who(ctx)}: retry {stage}" + (f" ({why})" if why else "")
        if fresh:
            if self._reset_code is None:
                return False
            self._reset_code(ctx.project, ctx.incident.ticket)  # rebuild from the branch's committed code
            reason += " from clean code"
        if action.get("model"):
            reason += f" on {action['model']}"
        if note is not None:
            reason += " with a note for Build"
        if stage == "build":  # held until the next build run starts (consume_note): the engine moves nothing
            self._repo.set_note_pending(ctx.incident.id, True)
        self._board.set_status(self._ref(ctx), RETRY_STATUS[stage], reason, ctx.incident.resolver_run_id)
        return True

    def _answer(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        question, answer, source = action.get("question"), action.get("answer"), action.get("source")
        if not (isinstance(question, str) and QUESTION_ID.match(question)):
            return False
        if not (_line(answer, 500) and _line(source, 500)):
            return False
        workspace = Path(ctx.project.workspace)
        if not answer_anywhere(workspace, question, str(answer), str(source)):
            return False
        # the stage that asked stopped the ticket as blocked: back to todo so plan runs again with the answer
        states, _ = self._board.read(workspace, ctx.project.name)
        if any(s.id == ctx.incident.ticket and s.status == "blocked" for s in states):
            reason = f"{self._who(ctx)}: answered {question} ({answer}); Plan runs again with it"
            self._board.set_status(self._ref(ctx), "todo", reason, ctx.incident.resolver_run_id)
        return True

    def _edit_ticket(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        title = action.get("title")
        if not isinstance(title, str) or not _line(title, 120):
            return False
        ref = self._ref(ctx)
        try:
            self._board.retitle(ref, title)
        except Conflict:
            return False
        issue = self._issues.for_project(ctx.project.id).get(ctx.incident.ticket)
        if issue is not None and not issue.comment_id:  # an adopted issue keeps its human title
            self._host.set_issue_title(
                self._host_project(ctx), issue.number, f"{ctx.incident.ticket}: {title}"
            )
        reason = f'{self._who(ctx)}: retitled to "{title}"; Plan runs again'
        self._board.set_status(ref, "todo", reason, ctx.incident.resolver_run_id)
        return True

    def _replan(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        fix = action.get("fix")
        # up to REPLAN_LIMIT per ticket on the resolver's own judgment; a replan a human asked for always
        human = ctx.incident.human_input or ctx.approved
        if not _lines(fix, 1500, 10) or (self._replans(ctx) >= REPLAN_LIMIT and not human):
            return False
        report = (
            reports_dir(Path(ctx.project.workspace)) / f"{ctx.incident.ticket}-replan-{ctx.incident.k}.md"
        )
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            f"# {ctx.incident.ticket} re-plan (incident #{ctx.incident.k})\n\n"
            f"{stage_note(Path(ctx.project.workspace), ctx.incident, action, str(fix))}\n"
        )
        self._repo.set_note_pending(ctx.incident.id, True)
        first = str(fix).strip().splitlines()[0]
        reason = f"{self._who(ctx)}: re-plan ({first})"
        self._board.set_status(self._ref(ctx), "todo", reason, ctx.incident.resolver_run_id)
        return True

    def _fix(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """A Build fix pass on the ticket's open MR with the resolver's note (the engine adds the files that
        conflict with the default branch); False without an open MR. At triage the fix pass for the feedback
        is due already: the note goes with it (a retry of build), so the reviewers' comments are kept."""
        note = action.get("note")
        if ctx.incident.trigger in (FEEDBACK, REVIEW_ROUNDS):  # the comments wait in the review report
            return self._retry(ctx, {**action, "type": "retry", "stage": "build"})
        if self._send_fix is None or not _lines(note, 4000, 20):
            return False
        try:
            self._send_fix(ctx.project, ctx.incident.ticket, str(note).strip())
        except Conflict:
            return False
        return True

    def _reply(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """The newest MR feedback needs no code change: the resolver's answer goes on the MR, the reviewers
        are asked again and the ticket is back in review."""
        body = action.get("body")
        if self._hands.reply is None or not _lines(body, 4000, 40):
            return False
        try:
            self._hands.reply(ctx.project, ctx.incident.ticket, str(body))
        except Conflict:
            return False
        return True

    def _ask_approval(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """The reviewers judged the MR good but did not approve: ask them plainly to approve. `mention`: the
        handle the reviewer said to use ("post `@proxima review and approve`"), when it is not its login."""
        if self._hands.ask_approval is None:
            return False
        mention = action.get("mention")
        handle = mention.strip().removeprefix("@") if isinstance(mention, str) else ""
        if handle and not _HANDLE.fullmatch(handle):
            return False
        return self._hands.ask_approval(ctx.project, ctx.incident.ticket, handle or None)

    def _dismiss(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """Nothing to do: a fix pass's question that needs nothing (settled, or not worth a round), or a
        stalled MR that needs only time (`wait_minutes`, default 30: a reviewer still at work). Closed, with
        why."""
        if not _line(_why(action), 200):
            return False
        if ctx.incident.trigger == STALLED:
            wait = action.get("wait_minutes", 30)
            if self._hands.stall_wait is None or not isinstance(wait, int) or isinstance(wait, bool):
                return False
            return self._hands.stall_wait(ctx.project, ctx.incident.ticket, wait)
        return ctx.incident.trigger == QUESTIONS

    def _rerun_ci(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """A red pipeline that is not the change's fault: its failed jobs run again (green → review, red
        again → the fix pass)."""
        if self._hands.rerun_ci is None:
            return False
        return self._hands.rerun_ci(ctx.project, ctx.incident.ticket)

    def _replans(self, ctx: ApplyContext) -> int:
        actions = self._repo.actions_for(ctx.project.id, ctx.incident.ticket)
        return sum(1 for text in actions if json.loads(text).get("type") == "replan")

    def escalate(self, ctx: ApplyContext, summary: str, ask: str) -> None:
        """The ticket waits in the Inbox with the ask; nothing goes to its issue (no comment, no label)."""
        self._repo.set_ask(ctx.incident.id, ask, summary or None)
