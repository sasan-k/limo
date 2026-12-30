"""Resolver audit: for each incident, why the ticket went to the resolver, who sent it, what the resolver
found and chose, and what came of it."""

import json
import re
from pathlib import Path
from typing import Any, Literal

from limo.agents.models import Run
from limo.agents.service import RunService
from limo.board.models import TicketMove
from limo.board.moves import MoveRepo
from limo.common.errors import NotFound
from limo.incidents.apply import to_plan
from limo.incidents.models import AuditMove, AuditOutcome, AuditRun, IncidentRow, ResolverAudit
from limo.incidents.repo import IncidentRepo
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.paths import incidents_dir, reports_dir

_WHY = {
    "question": "a blocking question is open on the ticket",
    "blocked": "the ticket was blocked: a stage stopped and could not go on",
    "crash": "the {agent} run failed with an error",
    "timeout": "the {agent} run timed out",
    "limits": "the {agent} run was interrupted after 2 or more build tries",
    "no-transition": "the {agent} run finished but did not move the ticket on (it stayed {status})",
    "human-reply": "you replied to an escalation in the Inbox",
    "send-back": "Verify sent the ticket back to Plan",
    "review-rounds": "its MR had as many review rounds as allowed",
    "feedback": "new feedback on its MR (review comments or a failed pipeline): triage before any fix pass",
    "stalled": "its MR had nothing new for checks in a row: the resolver looks before you",
    "questions": "the fix pass asked questions: the resolver answers what an agent can before you",
}
_CHOICE = {
    "plan": "Re-plan",
    "build": "Retry build",
    "verify": "Retry verify",
    "close": "Accept as is",
    "qa": "Retry QA",
    "docs": "Retry docs",
}
_FRONT = re.compile(r"^(diagnosis|confidence):\s*(.+)$", re.MULTILINE)
_STATUS = re.compile(r"^- ticket status: (\S+)", re.MULTILINE)
_REASONING = re.compile(r"^## Reasoning\n(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


def _read(path: Path) -> str | None:
    return path.read_text() if path.is_file() else None


def _audit_run(run: Run | None) -> AuditRun | None:
    if run is None:
        return None
    return AuditRun(
        id=run.id,
        agent=run.agent,
        status=run.status,
        model=run.model,
        error=run.error,
        args=run.args,
        cost=run.cost,
    )


def _action(row: IncidentRow) -> dict[str, Any] | None:
    try:
        value = json.loads(row.action or "")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def describe(action: dict[str, Any]) -> str:
    """An action in plain words: "retry build", "answer Q-3: use EUR", "re-plan: <fix>"..."""
    text = _describe(action)
    model = action.get("model")
    text = f"{text} · build model {model}" if model else text
    by = {"rule": " (a rule, no model)", "triage": " (the triage judge)"}.get(str(action.get("by")), "")
    return text + by


_PLAIN = {
    "rerun-ci": "run the failed pipeline jobs again",
    "ask-approval": "ask the reviewers plainly to approve (they judged it good)",
    "fallback": "the fix pass for the feedback, as it came (no triage decision)",
}


def _describe(action: dict[str, Any]) -> str:
    kind = action.get("type")
    if isinstance(kind, str) and kind in _PLAIN:
        return _PLAIN[kind]
    if kind == "retry":
        return f"retry {action.get('stage')}"
    if kind == "answer":
        return f"answer {action.get('question')}: {action.get('answer')}"
    if kind == "edit-ticket":
        return f'retitle the ticket to "{action.get("title")}"'
    if kind == "replan":
        return f"re-plan: {str(action.get('fix', '')).strip()}"
    if kind == "escalate":
        return f"escalate: {action.get('ask', '')}"
    if kind == "fix":
        return f"fix pass on the MR: {str(action.get('note', '')).strip()}"
    if kind == "reply":
        return f"answer on the MR, no code change: {str(action.get('body', '')).strip()}"
    if kind == "dismiss":
        return f"nothing to do: {action.get('why', '')}"
    return f"unknown action {kind!r}"


def _sent_to_you(row: IncidentRow) -> tuple[AuditOutcome, str]:
    if row.trigger == "send-back":
        return "sent_to_you", "Sent straight to you (a verify send-back never goes to the resolver)"
    return (
        "sent_to_you",
        "Sent straight to you: the resolver already tried twice since the last plan or reply",
    )


def _waiting(
    row: IncidentRow, action: dict[str, Any] | None, resolver: Run | None
) -> tuple[AuditOutcome, str]:
    """Outcome of an incident waiting on a human."""
    if resolver is None:
        return _sent_to_you(row)
    if resolver.status == "failed":
        return "failed", f"The resolver run failed ({resolver.error or 'no error recorded'}); sent to you"
    if to_plan(action):
        return "suggested", f"Suggested to {describe(action or {})}; waiting for you (Re-plan or Retry build)"
    if action is not None and action.get("type") == "escalate":
        return "escalated", f"Escalated to you: {action.get('ask', '')}"
    if action is None:
        return "failed", "The resolver gave no valid action; sent to you"
    return "failed", f"Its action ({describe(action)}) could not be applied; sent to you"


def outcome(
    row: IncidentRow, action: dict[str, Any] | None, resolver: Run | None
) -> tuple[AuditOutcome, str]:
    """(outcome, what happened in plain words)."""
    if row.status == "open":
        return "running", "The resolver is working on it"
    if row.status == "needs_human":
        result = _waiting(row, action, resolver)
        if row.reply:
            return result[0], f"{result[1]}. You replied; the resolver runs again with your reply"
        return result
    if row.reply:
        return "replied", f"You replied: {row.reply}. A new resolver run took it from there"
    if action is not None and action.get("by") == "human":
        if action.get("type") == "retry":
            return (
                "applied",
                f"You chose {_CHOICE.get(str(action.get('stage')), action.get('stage'))} in the Inbox",
            )
        return "applied", f"You approved the resolver's suggestion: {describe(action)}"
    if action is None:
        return "applied", "Closed"
    return "applied", f"Applied: {describe(action)}"


class ResolverAuditor:
    def __init__(
        self, projects: ProjectRepo, incidents: IncidentRepo, runs: RunService, moves: MoveRepo
    ) -> None:
        self._projects = projects
        self._incidents = incidents
        self._runs = runs
        self._moves = moves

    def entries(self, project_name: str, ticket: str | None = None) -> list[ResolverAudit]:
        """Every incident of the project (or of one ticket), newest first."""
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        opened = self._incidents.opened_at(project.id)
        moves = self._moves.by_run(project.name)
        rows = [r for r in self._incidents.list(project.id) if ticket is None or r.ticket == ticket]
        return [self._entry(project, row, opened.get(row.id, ""), moves) for row in reversed(rows)]

    def _run(self, run_id: str | None) -> Run | None:
        if run_id is None:
            return None
        try:
            return self._runs.get(run_id)
        except NotFound:
            return None

    def _entry(
        self, project: Project, row: IncidentRow, opened_at: str, moves: dict[str, list[TicketMove]]
    ) -> ResolverAudit:
        workspace = Path(project.workspace)
        bundle_path = incidents_dir(workspace) / f"{row.ticket}-{row.k}.md"
        report_path = reports_dir(workspace) / f"{row.ticket}-resolve-{row.k}.md"
        bundle, report = _read(bundle_path), _read(report_path)
        stage, resolver = self._run(row.run_id), self._run(row.resolver_run_id)
        action = _action(row)
        status = _STATUS.search(bundle or "")
        front = dict(_FRONT.findall(report or ""))
        reasoning = _REASONING.search(report or "")
        result, text = outcome(row, action, resolver)
        later = [
            r for r in self._incidents.list(project.id) if r.ticket == row.ticket and r.trigger == "feedback"
        ]
        came_back = any(r.k > row.k for r in later) if row.trigger == "feedback" else None
        why = _WHY.get(row.trigger, row.trigger).format(
            agent=stage.agent if stage else "stage", status=status.group(1) if status else "where it was"
        )
        return ResolverAudit(
            id=row.id,
            ticket=row.ticket,
            k=row.k,
            opened_at=opened_at,
            trigger=row.trigger,
            why=why[0].upper() + why[1:],
            sent_by=_sent_by(row.trigger),
            sent_by_text=_SENT_BY[_sent_by(row.trigger)],
            reply=row.reply,
            ticket_status=status.group(1) if status else None,
            stage_run=_audit_run(stage),
            resolver_run=_audit_run(resolver),
            diagnosis=front.get("diagnosis", "").strip() or None,
            confidence=front.get("confidence", "").strip() or None,
            reasoning=(reasoning.group(1).strip() if reasoning else "") or None,
            action=row.action,
            outcome=result,
            outcome_text=text,
            ask=row.ask,
            detail=row.detail,
            moves=[_audit_move(m) for m in moves.get(row.resolver_run_id or "", [])],
            bundle=str(bundle_path.relative_to(workspace)) if bundle is not None else None,
            report=str(report_path.relative_to(workspace)) if report is not None else None,
            decided_by=_decided_by(action, resolver),
            came_back=came_back,
        )


def _decided_by(action: dict[str, Any] | None, resolver: Run | None) -> "DecidedBy | None":
    """Who made the incident's decision: a rule (no model), the triage judge, the resolver or a person."""
    by = (action or {}).get("by")
    if by in ("rule", "triage", "human"):
        return by  # type: ignore[no-any-return]
    if resolver is not None:
        return "triage" if resolver.agent == "triage" else "resolver"
    return None


_SENT_BY = {
    "runner": "Limo's runner: it saw the ticket stuck while stepping the board",
    "human": "You: your reply in the Inbox (Continue)",
    "verify": "Verify: it sent the ticket back to Plan",
}


SentBy = Literal["runner", "human", "verify"]
DecidedBy = Literal["rule", "triage", "resolver", "human"]


def _sent_by(trigger: str) -> SentBy:
    if trigger == "human-reply":
        return "human"
    return "verify" if trigger == "send-back" else "runner"


def _audit_move(move: TicketMove) -> AuditMove:
    return AuditMove(at=move.at, from_status=move.from_status, to_status=move.to_status, reason=move.reason)
