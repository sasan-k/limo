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
from limo.incidents.repo import IncidentRepo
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


class ActionApplier:
    def __init__(
        self,
        board: TicketBoard,
        host: RepoHost,
        issues: IssueRepo,
        repo: IncidentRepo,
        send_fix: SendFix | None = None,
    ) -> None:
        self._board = board
        self._host = host
        self._issues = issues
        self._repo = repo
        self._send_fix = send_fix

    def apply(
        self, ctx: ApplyContext, action: dict[str, Any] | None, failure: str | None = None
    ) -> Literal["resolved", "needs_human"]:
        """`failure`: what went wrong when the resolver run itself failed (its error and the stage run's)."""
        try:
            if self._needs_approval(ctx, action):
                self._suggest(ctx, action)
                return "needs_human"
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

    def _needs_approval(self, ctx: ApplyContext, action: dict[str, Any] | None) -> bool:
        """A ticket whose build already ran goes back to Plan only when a human says so: re-planning it
        throws away built code and costs a new plan and build, so the resolver's call is a suggestion."""
        if ctx.approved or ctx.incident.human_input or not to_plan(action):
            return False
        states, _ = self._board.read(Path(ctx.project.workspace), ctx.project.name)
        return any(s.id == ctx.incident.ticket and s.build_tries > 0 for s in states)

    def _suggest(self, ctx: ApplyContext, action: dict[str, Any] | None) -> None:
        ticket = ctx.incident.ticket
        act = action or {}
        if act.get("type") == "replan":
            what = f"re-plan it with this fix: {str(act.get('fix', '')).strip()}"
        elif act.get("type") == "edit-ticket":
            what = f'retitle it to "{act.get("title", "")}" and re-plan it'
        else:
            what = "re-plan it"
        why = _why(act)
        summary = (
            f"The resolver suggests to {what}."
            + (f" Why: {why}." if why else "")
            + f" {ticket} is already built, so Limo did not send it back to Plan on its own."
        )
        self.escalate(ctx, summary, f"Re-plan {ticket} as suggested, or retry its build?")

    def approve(self, ctx: ApplyContext, action: dict[str, Any] | None) -> bool:
        """Apply a suggestion a human approved (Re-plan in the Inbox); False if it cannot be applied."""
        try:
            return self._handle(replace(ctx, approved=True), action)
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e

    def _who(self, ctx: ApplyContext) -> str:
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
        }
        kind = action.get("type")
        handler = handlers.get(kind) if isinstance(kind, str) else None
        return handler is not None and handler(ctx, action)

    def _ref(self, ctx: ApplyContext) -> TicketRef:
        return TicketRef(Path(ctx.project.workspace), ctx.project.name, ctx.incident.ticket)

    def _host_project(self, ctx: ApplyContext) -> HostProject:
        return HostProject(name=ctx.project.name, git_url=ctx.project.git_url, kind=ctx.project.host)

    def _retry(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        stage = action.get("stage")
        if not isinstance(stage, str) or stage not in RETRY_STATUS:
            return False
        note = action.get("note")
        if note is not None and (stage != "build" or not _lines(note, 2000, 10)):
            return False  # a note goes only to Build, ≤ 10 lines
        why = _why(action)
        reason = f"{self._who(ctx)}: retry {stage}" + (f" ({why})" if why else "")
        if note is not None:
            reason += " with a note for Build"
            self._repo.set_note_pending(ctx.incident.id, True)  # the next build run gets it (consume_note)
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
        if issue is not None:
            self._host.set_issue_title(
                self._host_project(ctx), issue.number, f"{ctx.incident.ticket}: {title}"
            )
        reason = f'{self._who(ctx)}: retitled to "{title}"; Plan runs again'
        self._board.set_status(ref, "todo", reason, ctx.incident.resolver_run_id)
        return True

    def _replan(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        fix = action.get("fix")
        # once per ticket on the resolver's own judgment; a replan a human asked for is always allowed
        human = ctx.incident.human_input or ctx.approved
        if not _lines(fix, 500, 3) or (self._has_replan(ctx) and not human):
            return False
        report = (
            reports_dir(Path(ctx.project.workspace)) / f"{ctx.incident.ticket}-replan-{ctx.incident.k}.md"
        )
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(f"{fix}\n")
        self._repo.set_note_pending(ctx.incident.id, True)
        first = str(fix).strip().splitlines()[0]
        reason = f"{self._who(ctx)}: re-plan ({first})"
        self._board.set_status(self._ref(ctx), "todo", reason, ctx.incident.resolver_run_id)
        return True

    def _fix(self, ctx: ApplyContext, action: dict[str, Any]) -> bool:
        """A Build fix pass on the ticket's open MR with the resolver's note (the engine adds the files that
        conflict with the default branch); False without an open MR."""
        note = action.get("note")
        if self._send_fix is None or not _lines(note, 4000, 20):
            return False
        try:
            self._send_fix(ctx.project, ctx.incident.ticket, str(note).strip())
        except Conflict:
            return False
        return True

    def _has_replan(self, ctx: ApplyContext) -> bool:
        actions = self._repo.actions_for(ctx.project.id, ctx.incident.ticket)
        return any(json.loads(text).get("type") == "replan" for text in actions)

    def escalate(self, ctx: ApplyContext, summary: str, ask: str) -> None:
        """The ticket waits in the Inbox with the ask; nothing goes to its issue (no comment, no label)."""
        self._repo.set_ask(ctx.incident.id, ask, summary or None)
