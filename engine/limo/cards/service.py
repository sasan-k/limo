import builtins
import json
from datetime import datetime

from limo.agents.settings_repo import AgentSettingsRepo
from limo.cards.models import AgentCard, AgentState, LastRun, Outcome, RecentRun
from limo.cards.repo import CardRepo, CardRow, RecentRunRow
from limo.common.constants import AGENT_NAMES
from limo.cost.pricing import format_usd


class AgentCardService:
    def __init__(self, repo: CardRepo, settings: AgentSettingsRepo, defaults: dict[str, str]) -> None:
        self._repo = repo
        self._settings = settings
        self._defaults = defaults

    def list(self) -> list[AgentCard]:
        rows = {r.agent: r for r in self._repo.latest_runs()}
        models = self._settings.all()
        return [_card(name, models.get(name, self._defaults[name]), rows.get(name)) for name in AGENT_NAMES]

    def recent_runs(self, limit: int) -> "builtins.list[RecentRun]":
        return [_recent(row) for row in self._repo.recent_runs(limit)]


def _recent(row: RecentRunRow) -> RecentRun:
    result, outcome = _result(row)
    return RecentRun(
        id=row.id,
        project=row.project,
        agent=row.agent,
        requirement=row.requirement,
        ticket=row.ticket,
        status=row.status,
        attempt=row.attempt,
        started_at=row.created_at,
        finished_at=row.finished_at,
        result=result,
        outcome=outcome,
        cost=format_usd(row.cost_micros),
    )


def _action(text: str) -> tuple[str, Outcome]:
    action = json.loads(text)
    kind = str(action.get("type", "?"))
    if kind == "escalate":
        return "escalated to you", "escalated"
    stage = action.get("stage")
    return (f"{kind} {stage}" if stage else kind), "done"


def _result(row: RecentRunRow) -> tuple[str, Outcome]:
    """What came of a run, in a few words, and how a human should read it."""
    if row.status in ("queued", "running"):
        return row.status, "running"
    if row.status != "succeeded":
        return (f"{row.status}: {row.error}" if row.error else row.status), "failed"
    if row.action is not None:
        return _action(row.action)
    if row.ticket is None or row.to_status is None:
        return "done", "done"
    if row.from_status is None:
        return f"ticket {row.to_status}", "done"
    if row.from_status == row.to_status:
        return f"stayed {row.to_status}", "no_change"
    return f"{row.from_status} → {row.to_status}", ("blocked" if row.to_status == "blocked" else "moved")


def _card(agent: str, model: str, row: CardRow | None) -> AgentCard:
    if row is None:
        return AgentCard(
            agent=agent,
            model=model,
            state="idle",
            project=None,
            requirement=None,
            ticket=None,
            cost=format_usd(0),
            last_run=None,
        )
    return AgentCard(
        agent=agent,
        model=model,
        state=_state(row),
        project=row.project,
        requirement=row.requirement,
        ticket=row.ticket,
        cost=format_usd(row.cost_micros),
        last_run=LastRun(
            id=row.run_id,
            status=row.status,
            tokens=row.tokens,
            started_at=row.created_at,
            finished_at=row.finished_at,
            duration_s=_duration(row),
            tries=row.attempt,
        ),
    )


def _state(row: CardRow) -> AgentState:
    if row.status in ("queued", "running"):
        return "active"
    if row.has_incident and row.agent != "resolver":
        return "stuck"
    return "idle"


def _duration(row: CardRow) -> int | None:
    if row.finished_at is None:
        return None
    elapsed = datetime.fromisoformat(row.finished_at) - datetime.fromisoformat(row.created_at)
    return int(elapsed.total_seconds())
