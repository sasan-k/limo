"""A ticket's troubleshooting report: one Markdown page with every record a person (or Claude) needs to see
why it is stuck: its state, Limo's MR record and merge log, its moves, every run (note, error, output tail,
report), the resolver's incidents, the review rounds and its branch. Read-only: no host or agent call."""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from limo.agents.models import Run
from limo.agents.reports import RunReports
from limo.board.models import TicketDetail
from limo.board.service import BoardService
from limo.common.errors import NotFound
from limo.hosts.repo import MergeRequestRepo, MrRecord
from limo.incidents.audit import ResolverAuditor
from limo.incidents.models import ResolverAudit
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.paths import reports_dir
from limo.vcs.git import GitError
from limo.vcs.worktrees import TicketWorkspaces

NOTE = 2000
ERROR = 2000
OUTPUT_TAIL = 2500
REPORT = 3000
REVIEW = 3000
MAX_CHARS = 250_000


def _cut(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + " …[cut]"


def _tail(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else "[cut]… " + text[-limit:]


def _block(text: str) -> list[str]:
    return ["````", text, "````"]


@dataclass
class TroubleshootSources:
    projects: ProjectRepo
    board: BoardService
    auditor: ResolverAuditor
    mrs: MergeRequestRepo
    reports: RunReports
    worktrees: TicketWorkspaces


def _facts(d: TicketDetail, now: str) -> list[str]:
    t = d.ticket
    lines = [
        f"# Troubleshooting {t.id}: {t.title}",
        f"Generated {now} (read-only snapshot).",
        "",
        "## Ticket",
        f"- status: {t.status} · requirement {t.requirement} · repo {t.repo or '-'}",
        f"- plan tries {t.plan_tries} · build tries {t.build_tries} · review rounds {d.review_rounds}"
        f" of {d.review_round_limit or 'no limit'}",
        f"- depends on: {', '.join(t.depends_on) or 'none'}"
        f" · waiting on: {', '.join(d.waiting_on) or 'none'}",
        f"- issue: {f'#{t.issue.number}' if t.issue else 'none'} · started by a human: {d.started}",
    ]
    if d.build_model:
        lines.append(f"- build model: {d.build_model.model} ({d.build_model.source})")
    return lines


def _mr(record: MrRecord) -> list[str]:
    fields = asdict(record)
    seen = fields.pop("seen", "")
    lines = [f"### !{record.number} ({record.state}) {record.url}"]
    lines += [f"- {k}: {v!r}" for k, v in fields.items() if k not in ("project_id", "ticket", "url")]
    lines.append(f"- seen comments: {seen.count(':') if seen else 0}")
    return lines


def _mrs(d: TicketDetail, records: list[MrRecord]) -> list[str]:
    lines = ["", "## Limo's MR records"]
    for record in records:
        lines += _mr(record)
    if not records:
        lines.append("- none")
    lines += ["", "## Merge log (oldest first)"]
    lines += [
        f"- {e.at}{f' … {e.last_at} ×{e.tries}' if e.tries > 1 else ''} !{e.number}: {e.text}"
        for e in reversed(d.merge_log)
    ] or ["- none"]
    return lines


def _moves(d: TicketDetail) -> list[str]:
    lines = ["", "## Status changes (oldest first)"]
    lines += [
        f"- {m.at} {m.from_status} → {m.to_status} by {m.by}{f' (run {m.run_id})' if m.run_id else ''}:"
        f" {m.reason}"
        for m in reversed(d.moves)
    ] or ["- none"]
    return lines


def _run_head(run: Run, n: int) -> list[str]:
    tokens = run.tokens
    used = f"{tokens.input}/{tokens.output}/{tokens.cache_read}/{tokens.cache_write}" if tokens else "-"
    return [
        f"### {n}. {run.agent} · {run.status} · {run.created_at} → {run.finished_at or 'not finished'}",
        f"- id {run.id} · args {run.args or '-'} · attempt {run.attempt} · model {run.model}",
        f"- ticket status {run.ticket_status or '?'} → {run.end_status or '?'} · cost ${run.cost or 0}"
        f" · tokens in/out/cache read/cache write {used} · tool calls {run.tool_calls}",
    ]


class TroubleshootReport:
    def __init__(self, sources: TroubleshootSources) -> None:
        self._s = sources

    def report(self, project_name: str, ticket: str) -> str:
        project = self._s.projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        d = self._s.board.ticket(project_name, ticket)
        lines = _facts(d, datetime.now(UTC).isoformat(timespec="seconds"))
        lines += _mrs(d, self._s.mrs.all_for_ticket(project.id, ticket))
        lines += _moves(d)
        lines += self._runs(d)
        lines += _incidents(self._s.auditor.entries(project_name, ticket))
        lines += _reviews(Path(project.workspace), ticket)
        lines += self._branch(project, ticket)
        text = "\n".join(lines) + "\n"
        return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n…[cut]\n"

    def _runs(self, d: TicketDetail) -> list[str]:
        runs = sorted([*d.runs, *d.shared_runs], key=lambda r: r.created_at)
        lines = ["", "## Runs (oldest first)"]
        for n, run in enumerate(runs, 1):
            lines += _run_head(run, n)
            if run.note:
                lines += ["- note given:", *_block(_cut(run.note, NOTE))]
            if run.error:
                lines += ["- error:", *_block(_cut(run.error, ERROR))]
            if run.output:
                lines += ["- final message (tail):", *_block(_tail(run.output, OUTPUT_TAIL))]
            report = self._report(run)
            if report:
                lines += ["- report file:", *_block(_cut(report, REPORT))]
        return lines if runs else [*lines, "- none"]

    def _report(self, run: Run) -> str | None:
        try:
            return self._s.reports.read(run.id)
        except NotFound:
            return None

    def _branch(self, project: Project, ticket: str) -> list[str]:
        try:
            state = self._s.worktrees.state_lines(project, ticket)
        except (GitError, OSError) as e:
            state = [f"- not read: {e}"]
        return ["", "## Branch (local git, as of the last fetch)", *state]


def _incidents(entries: list[ResolverAudit]) -> list[str]:
    lines = ["", "## Resolver incidents (oldest first)"]
    for e in reversed(entries):
        lines += [
            f"### #{e.k} · {e.opened_at} · trigger {e.trigger} · sent by {e.sent_by} · status then"
            f" {e.ticket_status or '?'}",
            f"- why: {e.why}",
            f"- outcome: {e.outcome} — {e.outcome_text}",
        ]
        for label, value in (
            ("human reply", e.reply),
            ("diagnosis", e.diagnosis),
            ("confidence", e.confidence),
            ("reasoning", e.reasoning),
            ("action", e.action),
            ("asked", e.ask),
            ("detail", e.detail),
        ):
            if value:
                lines.append(f"- {label}: {_cut(value, NOTE)}")
    return lines if entries else [*lines, "- none"]


def _reviews(workspace: Path, ticket: str) -> list[str]:
    lines = ["", "## MR review rounds (files Limo wrote for the fix passes)"]
    files = sorted(reports_dir(workspace).glob(f"{ticket}-review-*.md"))
    for f in files:
        lines += [f"### {f.name}", *_block(_cut(f.read_text(errors="ignore"), REVIEW))]
    return lines if files else [*lines, "- none"]
