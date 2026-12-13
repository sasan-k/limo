"""Summarize: one Haiku call, no tools, over everything recorded about a ticket (ticket details)."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from limo.board.service import BoardService
from limo.common.errors import ExternalError, NotFound
from limo.cost.pricing import cost_micros, format_usd
from limo.cost.repo import PriceRepo, TicketCall
from limo.cost.service import CostService
from limo.incidents.audit import ResolverAuditor
from limo.llm.ports import AgentCli, CliRequest, LlmClient, LlmError, LlmRequest, LlmUsage
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.summary.bundle import ticket_bundle
from limo.summary.models import TicketSummary
from limo.summary.repo import SummaryRepo, SummaryRow

SUMMARY_MODEL = "claude-haiku-5-5"

SYSTEM = """You summarize the history of one ticket in a software factory (Limo) for a busy human.
Agents work each ticket in stages: plan, build, then (when on) verify and close; then a merge request is
reviewed and merged. When a ticket gets stuck, a resolver agent diagnoses it and acts or asks a human.

You get everything recorded about the ticket: its status changes, every agent run with its result,
resolver incidents and MR review feedback. Reply with 3 to 6 short markdown bullets, nothing else:
- what happened from the start to now, in order, in plain words
- what failed and the reason (quote the real cause when the records show it)
- what succeeded
- where it stands now and what it waits on, if anything
Each bullet is one sentence. No headings, no preamble, no run ids, no guessing beyond the records.
If the records do not show why something failed, say so."""

# (system, prompt, model) → (text, tokens, cost in micro-USD)
Backend = Callable[[str, str, str], tuple[str, LlmUsage, int]]


def api_backend(llm: LlmClient, prices: PriceRepo) -> Backend:
    def call(system: str, prompt: str, model: str) -> tuple[str, LlmUsage, int]:
        messages = [{"role": "user", "content": prompt}]
        try:
            response = llm.create(LlmRequest(model=model, system=system, messages=messages, tools=[]))
        except LlmError as e:
            raise ExternalError("summary_failed", f"summary failed: {e}") from e
        text = "\n".join(str(b.get("text", "")) for b in response.content if b.get("type") == "text")
        return text, response.usage, cost_micros(response.usage, prices.get(model))

    return call


def cli_backend(cli: AgentCli, work_dir: Path, timeout_s: float) -> Backend:
    """A `claude -p` session with no tools and no MCP server: one answer, no agent loop."""

    def call(system: str, prompt: str, model: str) -> tuple[str, LlmUsage, int]:
        work_dir.mkdir(parents=True, exist_ok=True)
        key = uuid4().hex
        system_file, mcp_file = work_dir / f"{key}-system.md", work_dir / f"{key}-mcp.json"
        try:
            system_file.write_text(system)
            mcp_file.write_text(json.dumps({"mcpServers": {}}))
            request = CliRequest(
                model=model,
                task=prompt,
                system_prompt_file=system_file,
                mcp_config_file=mcp_file,
                cwd=work_dir,
                timeout_s=timeout_s,
            )
            result = cli.run(request, lambda _: None)
        except LlmError as e:
            raise ExternalError("summary_failed", f"summary failed: {e}") from e
        finally:
            system_file.unlink(missing_ok=True)
            mcp_file.unlink(missing_ok=True)
        if not result.ok:
            raise ExternalError("summary_failed", f"summary failed: {result.error}")
        return result.text, result.usage, result.cost_micros

    return call


@dataclass(frozen=True)
class SummarySources:
    projects: ProjectRepo
    board: BoardService
    auditor: ResolverAuditor
    summaries: SummaryRepo
    costs: CostService  # every call is charged to its ticket


class TicketSummarizer:
    def __init__(self, sources: SummarySources, backend: Backend, model: str = SUMMARY_MODEL) -> None:
        self._s = sources
        self._backend = backend
        self._model = model

    def latest(self, project_name: str, ticket: str) -> TicketSummary | None:
        row = self._s.summaries.get(self._project(project_name).id, ticket)
        return None if row is None else _summary(ticket, row)

    def summarize(self, project_name: str, ticket: str) -> TicketSummary:
        """Read every record of the ticket, ask the model for a few bullets, keep them as its summary."""
        project = self._project(project_name)
        detail = self._s.board.ticket(project_name, ticket)
        incidents = self._s.auditor.entries(project_name, ticket)
        bundle = ticket_bundle(detail, incidents, Path(project.workspace))
        text, usage, cost = self._backend(SYSTEM, bundle, self._model)
        self._s.costs.record_ticket_call(project.id, ticket, TicketCall("summary", self._model, usage, cost))
        if not text.strip():
            raise ExternalError("summary_failed", "summary failed: the model returned no text")
        row = SummaryRow(text.strip(), self._model, cost, datetime.now(UTC).isoformat())
        self._s.summaries.put(project.id, ticket, row)
        return _summary(ticket, row)

    def _project(self, name: str) -> Project:
        project = self._s.projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project


def _summary(ticket: str, row: SummaryRow) -> TicketSummary:
    return TicketSummary(
        ticket=ticket,
        text=row.text,
        model=row.model,
        cost=format_usd(row.cost_micros),
        created_at=row.created_at,
    )
