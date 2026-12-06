"""Everything recorded about one ticket, as one text for the summary model (oldest first)."""

from pathlib import Path

from limo.agents.models import Run
from limo.board.models import TicketDetail
from limo.incidents.models import ResolverAudit
from limo.requirements.paths import reports_dir

RUN_OUTPUT = 1500  # characters of each run's final message
NOTE = 800
PLAN = 1200
REVIEW = 1000
MAX_BYTES = 100_000  # the CLI gets the bundle as one argument (Linux caps one at 128 KiB)


def _cut(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + " …[cut]"


def _facts(detail: TicketDetail) -> list[str]:
    t = detail.ticket
    lines = [
        f"# {t.id}: {t.title}",
        f"Requirement {t.requirement} · status now: {t.status} · plan tries {t.plan_tries}"
        f" · build tries {t.build_tries}",
    ]
    if t.depends_on:
        lines.append(f"Depends on: {', '.join(t.depends_on)}")
    if t.issue:
        lines.append(f"Issue #{t.issue.number}")
    if t.mr:
        lines.append(f"{t.mr.kind} #{t.mr.number}: {t.mr.state}")
    return lines


def _moves(detail: TicketDetail) -> list[str]:
    lines = ["", "## Status changes (oldest first)"]
    lines += [
        f"- {m.at} {m.from_status} → {m.to_status} by {m.by}: {m.reason}" for m in reversed(detail.moves)
    ] or ["- none"]
    return lines


def _run(run: Run) -> list[str]:
    head = f"### {run.agent} run · {run.status} · attempt {run.attempt} · {run.created_at}"
    if run.args:
        head += f" · args {run.args}"
    if run.cost:
        head += f" · ${run.cost}"
    lines = [head]
    if run.note:
        lines.append(f"note given: {_cut(run.note, NOTE)}")
    if run.error:
        lines.append(f"error: {_cut(run.error, NOTE)}")
    if run.output:
        lines.append(f"final message: {_cut(run.output, RUN_OUTPUT)}")
    return lines


def _incident(entry: ResolverAudit) -> list[str]:
    lines = [
        f"### incident {entry.k} · {entry.opened_at}",
        f"why: {entry.why}",
        f"sent by: {entry.sent_by_text}",
    ]
    if entry.reply:
        lines.append(f"human reply: {_cut(entry.reply, NOTE)}")
    if entry.diagnosis:
        lines.append(
            f"resolver diagnosis ({entry.confidence or 'confidence ?'}): {_cut(entry.diagnosis, NOTE)}"
        )
    if entry.action:
        lines.append(f"action: {_cut(entry.action, NOTE)}")
    lines.append(f"result: {entry.outcome_text}")
    if entry.ask:
        lines.append(f"asked the human: {_cut(entry.ask, NOTE)}")
    return lines


def _reviews(workspace: Path, ticket: str) -> list[str]:
    files = sorted(reports_dir(workspace).glob(f"{ticket}-review-*.md"))
    lines: list[str] = []
    for f in files:
        lines += [f"### {f.stem}", _cut(f.read_text(errors="ignore"), REVIEW)]
    return ["", "## MR review feedback (oldest first)", *lines] if lines else []


def ticket_bundle(detail: TicketDetail, incidents: list[ResolverAudit], workspace: Path) -> str:
    lines = _facts(detail)
    if detail.plan:
        lines += ["", "## Plan (start)", _cut(detail.plan, PLAN)]
    lines += _moves(detail)
    lines += ["", "## Agent runs (oldest first)"]
    for run in reversed(detail.runs):
        lines += _run(run)
    if not detail.runs:
        lines.append("- none")
    if incidents:
        lines += ["", "## Resolver incidents (oldest first)"]
        for entry in reversed(incidents):
            lines += _incident(entry)
    lines += _reviews(workspace, detail.ticket.id)
    text = "\n".join(lines)
    data = text.encode()
    return text if len(data) <= MAX_BYTES else data[:MAX_BYTES].decode(errors="ignore") + "\n…[cut]"
