from dataclasses import dataclass
from datetime import UTC, datetime

from limo.common.errors import NotFound
from limo.cost.models import (
    AgentTicketCost,
    CostOverall,
    CostTotals,
    Price,
    PriceIn,
    RequirementCost,
    TicketSpend,
    TokenCounts,
)
from limo.cost.ports import RequirementIndex
from limo.cost.pricing import PriceMicros, batch_share, cost_micros, format_usd, to_micros
from limo.cost.repo import PriceRepo, TicketCall, UsageRepo, UsageRow
from limo.llm.ports import LlmUsage
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo


def month_start(now: datetime | None = None) -> datetime:
    """The 1st of this month, 00:00 in the machine's time zone, as UTC (how calls are stamped)."""
    local = (now or datetime.now(UTC)).astimezone()
    first = datetime(local.year, local.month, 1)  # naive: that day's own offset, not today's (DST)
    return first.astimezone(UTC)


@dataclass(frozen=True)
class CallRef:
    run_id: str
    project_id: str
    agent: str
    ticket: str | None
    bill_to: str | None = None  # a run with no ticket whose cost is the ticket's (a token audit of it)


class CostService:
    def __init__(
        self,
        prices: PriceRepo,
        usage: UsageRepo,
        projects: ProjectRepo,
        requirements: RequirementIndex | None = None,
    ) -> None:
        self._requirements = requirements
        self._prices = prices
        self._usage = usage
        self._projects = projects

    def set_price(self, model: str, data: PriceIn) -> Price:
        self._prices.set(
            model,
            PriceMicros(
                to_micros(data.input),
                to_micros(data.output),
                to_micros(data.cache_read),
                to_micros(data.cache_write),
            ),
        )
        return self._to_price(model, self._prices.get(model))

    def list_prices(self) -> list[Price]:
        return [self._to_price(model, price) for model, price in self._prices.list()]

    def record(self, ref: CallRef, seq: int, model: str, usage: LlmUsage) -> None:
        price = self._prices.get(model)
        self._add(ref, (seq, model), usage, cost_micros(usage, price), price is not None)

    def record_billed(self, ref: CallRef, seq: int, model: str, usage: LlmUsage, cost: int) -> None:
        """Usage whose cost was reported by the provider (claude CLI, ADR-14), not the price table."""
        self._add(ref, (seq, model), usage, cost, True)

    def _add(self, ref: CallRef, call: tuple[int, str], usage: LlmUsage, cost: int, priced: bool) -> None:
        seq, model = call
        self._usage.add(
            UsageRow(
                run_id=ref.run_id,
                project_id=ref.project_id,
                agent=ref.agent,
                ticket=ref.ticket or ref.bill_to,
                seq=seq,
                model=model,
                usage=usage,
                cost_micros=cost,
                priced=priced,
            )
        )

    def record_ticket_call(self, project_id: str, ticket: str, call: TicketCall) -> None:
        """A model call charged to the ticket that is not an agent run (Summarize)."""
        self._usage.add_ticket_cost(project_id, ticket, call)

    def ticket_extra(self, project_id: str, ticket: str) -> list[TicketSpend]:
        """What the ticket cost outside its own runs, per agent (UsageRepo.outside_runs)."""
        return [
            TicketSpend(agent=s.agent, calls=s.calls, tokens=s.tokens, cost=format_usd(s.micros))
            for s in self._usage.outside_runs(project_id, ticket)
        ]

    def run_summary(self, run_id: str) -> tuple[TokenCounts, str]:
        tokens, micros = self._usage.run_sum(run_id)
        return tokens, format_usd(micros)

    def overall(self) -> CostOverall:
        month = self._usage.all_spent(month_start().isoformat())
        return CostOverall(overall=format_usd(self._usage.all_spent()), month=format_usd(month))

    def totals(self, project_name: str) -> CostTotals:
        """Project cost by agent, ticket, agent on ticket and requirement document; each agent-on-ticket
        row names its requirement so the UI can filter by requirement and agent."""
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        ticket_rq = self._requirements.ticket_requirements(project) if self._requirements else {}
        per_agent: dict[str, int] = {}
        per_ticket: dict[str, int] = {}
        per_rq: dict[str, int] = {}
        per_pair: dict[tuple[str, str, str | None], int] = {}
        overall = 0
        for agent, ticket, run_rq, micros in _split_batches(self._usage.project_rows(project.id)):
            key = ticket or "none"
            requirement = ticket_rq.get(ticket, run_rq) if ticket else run_rq
            per_agent[agent] = per_agent.get(agent, 0) + micros
            per_ticket[key] = per_ticket.get(key, 0) + micros
            if requirement:
                per_rq[requirement] = per_rq.get(requirement, 0) + micros
            pair = (agent, key, requirement)
            per_pair[pair] = per_pair.get(pair, 0) + micros
            overall += micros
        return CostTotals(
            per_agent={agent: format_usd(m) for agent, m in per_agent.items()},
            per_ticket={ticket: format_usd(m) for ticket, m in per_ticket.items()},
            per_agent_ticket=[
                AgentTicketCost(agent=a, ticket=t, requirement=rq, cost=format_usd(m))
                for (a, t, rq), m in per_pair.items()
            ],
            per_requirement=self._per_requirement(project, ticket_rq, per_rq),
            overall=format_usd(overall),
        )

    def _per_requirement(
        self, project: Project, ticket_rq: dict[str, str], per_rq: dict[str, int]
    ) -> list[RequirementCost]:
        if self._requirements is None:
            return []
        return [
            RequirementCost(
                requirement=info.id,
                title=info.title,
                status=info.status,
                tickets=sorted((t for t, rq in ticket_rq.items() if rq == info.id), key=_id_number),
                cost=format_usd(per_rq.get(info.id, 0)),
            )
            for info in self._requirements.requirements(project)
        ]

    @staticmethod
    def _to_price(model: str, price: PriceMicros | None) -> Price:
        if price is None:
            return Price(
                model=model,
                input="0.000000",
                output="0.000000",
                cache_read="0.000000",
                cache_write="0.000000",
            )
        return Price(
            model=model,
            input=format_usd(price.input),
            output=format_usd(price.output),
            cache_read=format_usd(price.cache_read),
            cache_write=format_usd(price.cache_write),
        )


def _split_batches(
    rows: list[tuple[str, str | None, str | None, str, int]],
) -> list[tuple[str, str | None, str | None, int]]:
    """A batch plan run's cost shared evenly by the tickets it planned (the first ones take the leftover
    micro-dollars); every other row as it is."""
    out: list[tuple[str, str | None, str | None, int]] = []
    for agent, ticket, run_rq, batch, micros in rows:
        tickets = batch.split()
        if not tickets:
            out.append((agent, ticket, run_rq, micros))
            continue
        out += [(agent, t, run_rq, batch_share(micros, tickets, t)) for t in tickets]
    return out


def _id_number(ticket: str) -> int:
    digits = ticket.rpartition("-")[2]
    return int(digits) if digits.isdigit() else 0
