from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from limo.cost.models import TokenCounts
from limo.cost.pricing import PriceMicros, batch_share
from limo.llm.ports import LlmUsage
from limo.store.db import connect


class PriceRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, model: str) -> PriceMicros | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT input_micros, output_micros, cache_read_micros, cache_write_micros"
                " FROM prices WHERE model = ?",
                (model,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return PriceMicros(row[0], row[1], row[2], row[3])

    def set(self, model: str, price: PriceMicros) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO prices (model, input_micros, output_micros, cache_read_micros,"
                " cache_write_micros, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(model) DO UPDATE SET input_micros = excluded.input_micros,"
                " output_micros = excluded.output_micros, cache_read_micros = excluded.cache_read_micros,"
                " cache_write_micros = excluded.cache_write_micros, updated_at = excluded.updated_at",
                (
                    model,
                    price.input,
                    price.output,
                    price.cache_read,
                    price.cache_write,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def list(self) -> list[tuple[str, PriceMicros]]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT model, input_micros, output_micros, cache_read_micros, cache_write_micros"
                " FROM prices ORDER BY model"
            ).fetchall()
        finally:
            conn.close()
        return [(row[0], PriceMicros(row[1], row[2], row[3], row[4])) for row in rows]


@dataclass(frozen=True)
class UsageRow:
    run_id: str
    project_id: str
    agent: str
    ticket: str | None
    seq: int
    model: str
    usage: LlmUsage
    cost_micros: int
    priced: bool


@dataclass(frozen=True)
class TicketCall:
    """One model call that is not an agent run, as `agent` (e.g. summary)."""

    agent: str
    model: str
    usage: LlmUsage
    cost_micros: int


@dataclass(frozen=True)
class Spend:
    agent: str
    calls: int  # runs, or calls that are not runs
    tokens: TokenCounts
    micros: int


class UsageRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, row: UsageRow) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO usage (run_id, project_id, agent, ticket, seq, model, input_tokens,"
                " output_tokens, cache_read_tokens, cache_write_tokens, cost_micros, priced, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row.run_id,
                    row.project_id,
                    row.agent,
                    row.ticket,
                    row.seq,
                    row.model,
                    row.usage.input_tokens,
                    row.usage.output_tokens,
                    row.usage.cache_read_tokens,
                    row.usage.cache_write_tokens,
                    row.cost_micros,
                    int(row.priced),
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def run_sum(self, run_id: str) -> tuple[TokenCounts, int]:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0),"
                " COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_write_tokens), 0),"
                " COALESCE(SUM(cost_micros), 0) FROM usage WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        finally:
            conn.close()
        tokens = TokenCounts(input=row[0], output=row[1], cache_read=row[2], cache_write=row[3])
        return tokens, row[4]

    def project_rows(self, project_id: str) -> list[tuple[str, str | None, str | None, str, int]]:
        """(agent, ticket, the run's requirement, the tickets a batch plan run planned, cost) per agent,
        ticket, run requirement and batch (a batch run has no ticket; its note lists them); then the
        ticket's calls that are not runs (ticket_costs: Summarize), with no requirement of their own."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT u.agent, u.ticket, r.requirement,"
                " CASE WHEN u.ticket IS NULL AND r.args = 'batch' THEN COALESCE(r.note, '') ELSE '' END"
                " AS batch, SUM(u.cost_micros) FROM usage u"
                " JOIN runs r ON r.id = u.run_id WHERE u.project_id = ?"
                " GROUP BY u.agent, u.ticket, r.requirement, batch"
                " UNION ALL SELECT agent, ticket, NULL, '', SUM(cost_micros) FROM ticket_costs"
                " WHERE project_id = ? GROUP BY agent, ticket ORDER BY 1, 2",
                (project_id, project_id),
            ).fetchall()
        finally:
            conn.close()
        return [(row[0], row[1], row[2], row[3], row[4]) for row in rows]

    def all_spent(self, since: str = "") -> int:
        """Cost of every recorded call from `since` (UTC ISO time; default: all) on, across all projects:
        runs' and the calls that are not runs."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT (SELECT COALESCE(SUM(cost_micros), 0) FROM usage WHERE created_at >= ?)"
                " + (SELECT COALESCE(SUM(cost_micros), 0) FROM ticket_costs WHERE created_at >= ?)",
                (since, since),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def add_ticket_cost(self, project_id: str, ticket: str, call: TicketCall) -> None:
        """A model call charged to the ticket that is not an agent run (Summarize)."""
        u = call.usage
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO ticket_costs (project_id, ticket, agent, model, input_tokens, output_tokens,"
                " cache_read_tokens, cache_write_tokens, cost_micros, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    ticket,
                    call.agent,
                    call.model,
                    u.input_tokens,
                    u.output_tokens,
                    u.cache_read_tokens,
                    u.cache_write_tokens,
                    call.cost_micros,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def ticket_spent(self, project_id: str, ticket: str) -> int:
        """Everything the ticket cost: its runs, runs charged to it, its share of batch plan runs and its
        calls that are not runs."""
        return sum(self.agent_spent(project_id, ticket).values())

    def agent_spent(self, project_id: str, ticket: str) -> dict[str, int]:
        """The ticket's cost per agent (see ticket_spent)."""
        out: dict[str, int] = {}
        for spend in self._own(project_id, ticket) + self.outside_runs(project_id, ticket):
            out[spend.agent] = out.get(spend.agent, 0) + spend.micros
        return out

    def outside_runs(self, project_id: str, ticket: str) -> list[Spend]:
        """What the ticket cost outside its own runs, per agent: runs with no ticket charged to it (a token
        audit of it), its share of batch plan runs, and its calls that are not runs (Summarize)."""
        conn = connect(self._db_path)
        try:
            charged = conn.execute(
                f"SELECT u.agent, COUNT(DISTINCT u.run_id), {_SUMS} FROM usage u"  # noqa: S608
                " JOIN runs r ON r.id = u.run_id WHERE u.project_id = ? AND u.ticket = ?"
                " AND r.ticket IS NULL GROUP BY u.agent",
                (project_id, ticket),
            ).fetchall()
            calls = conn.execute(
                f"SELECT agent, COUNT(*), {_SUMS} FROM ticket_costs"  # noqa: S608
                " WHERE project_id = ? AND ticket = ? GROUP BY agent",
                (project_id, ticket),
            ).fetchall()
            batches = conn.execute(
                f"SELECT u.agent, r.note, {_SUMS} FROM usage u JOIN runs r ON r.id = u.run_id"  # noqa: S608
                " WHERE u.project_id = ? AND u.ticket IS NULL AND r.args = 'batch'"
                " AND (' ' || COALESCE(r.note, '') || ' ') LIKE ? GROUP BY u.run_id, u.agent",
                (project_id, f"% {ticket} %"),
            ).fetchall()
        finally:
            conn.close()
        out = [_spend(row[0], row[1], row[2:]) for row in [*charged, *calls]]
        for agent, note, *sums in batches:
            tickets = str(note).split()
            out.append(_spend(agent, 1, [batch_share(int(n), tickets, ticket) for n in sums]))
        return _merged(out)

    def _own(self, project_id: str, ticket: str) -> list[Spend]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                f"SELECT u.agent, COUNT(DISTINCT u.run_id), {_SUMS} FROM usage u"  # noqa: S608
                " JOIN runs r ON r.id = u.run_id WHERE u.project_id = ? AND u.ticket = ?"
                " AND r.ticket IS NOT NULL GROUP BY u.agent",
                (project_id, ticket),
            ).fetchall()
        finally:
            conn.close()
        return [_spend(row[0], row[1], row[2:]) for row in rows]


_SUMS = (
    "COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0), COALESCE(SUM(cache_read_tokens), 0),"
    " COALESCE(SUM(cache_write_tokens), 0), COALESCE(SUM(cost_micros), 0)"
)


def _spend(agent: str, calls: int, sums: Sequence[int]) -> Spend:
    tokens = TokenCounts(input=sums[0], output=sums[1], cache_read=sums[2], cache_write=sums[3])
    return Spend(agent=str(agent), calls=int(calls), tokens=tokens, micros=int(sums[4]))


def _merged(spends: list[Spend]) -> list[Spend]:
    """One Spend per agent, in first-seen order."""
    out: dict[str, Spend] = {}
    for s in spends:
        prev = out.get(s.agent)
        if prev is None:
            out[s.agent] = s
            continue
        t, p = s.tokens, prev.tokens
        tokens = TokenCounts(
            input=t.input + p.input,
            output=t.output + p.output,
            cache_read=t.cache_read + p.cache_read,
            cache_write=t.cache_write + p.cache_write,
        )
        out[s.agent] = Spend(s.agent, prev.calls + s.calls, tokens, prev.micros + s.micros)
    return list(out.values())
