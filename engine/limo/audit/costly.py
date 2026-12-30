"""The high-cost runs of an audited scope and why each cost what it did: what its money bought (by kind of
token), how that compares with the agent's usual run, what started it, and the causes the rules can price.
Rules only; the auditor agent starts from these to find the root cause."""

from dataclasses import dataclass
from statistics import median
from typing import Literal

from pydantic import BaseModel

from limo.agents.models import Run
from limo.audit.analysis import ContextReport, ToolRead
from limo.cost.models import TokenCounts

MAX_COSTLY = 5
COVER = 0.5  # the dearest runs that together make half of the scope's cost are high cost
TIMES_USUAL = 2.0  # so is a run that cost this many times its agent's usual run ...
MIN_SHARE = 0.05  # ... unless it is a tiny part of the scope's cost
MIN_PEERS = 3  # fewer other runs than this say nothing about what is usual
MIN_REASON = 0.03  # a cause worth less than this part of the run's cost is noise
BIG_RESULTS = 5
NOTE_CHARS = 300

# Prices relative to a model's input price (platform.claude.com/docs/en/about-claude/pricing). Only the ratios
# are used: a run's real cost is split by them, so its parts always add up to what was billed.
OUTPUT = 5.0
WRITE_5M = 1.25
WRITE_1H = 2.0
CACHE_READ = 0.1
CACHE_READ_BY_MODEL = {
    "claude-opus-5-5": 0.05,
    "claude-opus-5-6": 0.05,
    "claude-sonnet-5-5": 0.05,
    "claude-sonnet-5-6": 0.05,
    "claude-fable-5-1": 0.025,
    "claude-fable-5-2": 0.025,
}
LONG_PROMPT_MODEL = "claude-haiku-5-5"  # a turn whose prompt is over LONG_PROMPT costs LONG_TIMES as much
LONG_PROMPT = 100_000
LONG_TIMES = 5

CostKind = Literal["output", "cache_write", "cache_read", "input"]
KINDS: tuple[CostKind, ...] = ("output", "cache_write", "cache_read", "input")
KIND_WORDS: dict[CostKind, str] = {
    "output": "output (answers, tool arguments and thinking)",
    "cache_write": "new prompt content (cache writes)",
    "cache_read": "re-sending the session each turn (cache reads)",
    "input": "uncached input",
}
ReasonKind = Literal[
    "did_not_finish", "repeat_run", "above_usual", "other_model", "long_prompt", "cache_missed",
    "extra_sessions", "big_results",
]  # fmt: skip


class CostPart(BaseModel):
    kind: CostKind
    tokens: int
    cost: str  # ≈: the billed cost split by the model's price ratios


class CostReason(BaseModel):
    kind: ReasonKind
    cost: str | None  # ≈ how much of the run's cost it explains (None: cannot be priced); reasons overlap
    detail: str


class CostlyRun(BaseModel):
    run_id: str
    agent: str
    ticket: str | None
    attempt: int
    status: str
    model: str
    cost: str
    share: float  # of the scope's cost, 0-1
    usual_cost: str | None  # median of the agent's other finished runs in the project (None: too few)
    times_usual: float | None
    parts: list[CostPart]  # largest first
    reasons: list[CostReason]  # largest first
    started_after: str | None  # the ticket's run just before it, and how that ended
    note: str | None  # what the run was told on top of its usual task (a replan, review feedback)
    big_results: list[ToolRead]  # tool results that cost most to send and keep


@dataclass(frozen=True)
class RunFacts:
    run: Run
    report: ContextReport | None
    missed: list[tuple[int, str]]  # cache refreshes that are not session starts: tokens, detail


@dataclass(frozen=True)
class _Rates:
    """USD per token of each kind, fitted to the run's billed cost."""

    output: float
    cache_write: float
    cache_read: float
    input: float
    long: TokenCounts  # tokens of turns billed at the long-prompt price

    def of(self, kind: CostKind) -> float:
        return float(getattr(self, kind))

    def cost(self, kind: CostKind, tokens: TokenCounts) -> float:
        extra = (LONG_TIMES - 1) * int(getattr(self.long, kind))
        return self.of(kind) * (int(getattr(tokens, kind)) + extra)


def usd(cost: str | None) -> float:
    try:
        return float(cost or 0)
    except ValueError:
        return 0.0


def _fmt(cost: float) -> str:
    return f"{cost:.6f}"


def _short(n: float) -> str:
    return f"{n / 1000:.0f}k" if n >= 1000 else f"{n:.0f}"


def _dated(model: str, name: str) -> bool:
    """`name`, or a dated or prefixed id of it (claude-haiku-5-5-20261001, anthropic/claude-haiku-5-5)."""
    return name in model


def _long_tokens(run: Run, report: ContextReport | None) -> TokenCounts:
    turns = [t for s in report.sessions for t in s.turns] if report else []
    long = (
        [t for t in turns if t.context_tokens > LONG_PROMPT] if _dated(run.model, LONG_PROMPT_MODEL) else []
    )
    return TokenCounts(
        input=sum(t.input_tokens for t in long),
        output=sum(t.output_tokens for t in long),
        cache_read=sum(t.cache_read_tokens for t in long),
        cache_write=sum(t.cache_write_tokens for t in long),
    )


def _write_weight(report: ContextReport | None) -> float:
    """Between the 5 min and the 1 h price, by what the turns wrote (no transcript: 1 h, as the CLI does)."""
    turns = [t for s in report.sessions for t in s.turns] if report else []
    written = sum(t.cache_write_tokens for t in turns)
    if not written:
        return WRITE_1H
    kept_1h = sum(t.cache_write_1h_tokens for t in turns) / written
    return WRITE_5M + (WRITE_1H - WRITE_5M) * kept_1h


def _rates(run: Run, tokens: TokenCounts, report: ContextReport | None) -> _Rates:
    read = next((w for name, w in CACHE_READ_BY_MODEL.items() if _dated(run.model, name)), CACHE_READ)
    unit = _Rates(OUTPUT, _write_weight(report), read, 1.0, _long_tokens(run, report))
    units = sum(unit.cost(k, tokens) for k in KINDS)
    base = usd(run.cost) / units if units else 0.0
    return _Rates(unit.output * base, unit.cache_write * base, read * base, base, unit.long)


def _tokens(run: Run) -> TokenCounts:
    return run.tokens or TokenCounts(input=0, output=0, cache_read=0, cache_write=0)


def _parts(run: Run, rates: _Rates) -> list[CostPart]:
    tokens = _tokens(run)
    parts = [(rates.cost(k, tokens), k) for k in KINDS if getattr(tokens, k)]
    return [
        CostPart(kind=k, tokens=getattr(tokens, k), cost=_fmt(cost))
        for cost, k in sorted(parts, key=lambda p: p[0], reverse=True)
    ]


def _above_usual(run: Run, rates: _Rates, peers: list[Run]) -> list[CostReason]:
    """Per kind of token: more of it than the agent's usual run on this model, priced at this run's rates."""
    same = [_tokens(p) for p in peers if p.model == run.model]
    if len(same) < MIN_PEERS:
        return []
    out = []
    for kind in KINDS:
        mine, usual = getattr(_tokens(run), kind), median(getattr(t, kind) for t in same)
        if mine > usual:
            detail = f"{KIND_WORDS[kind]}: {_short(mine)} tokens; its usual run has {_short(usual)}"
            cost = _fmt((mine - usual) * rates.of(kind))
            out.append(CostReason(kind="above_usual", cost=cost, detail=detail))
    return out


def _other_model(run: Run, peers: list[Run]) -> list[CostReason]:
    others = [p for p in peers if p.model != run.model]
    if len(peers) < MIN_PEERS or len(others) * 2 <= len(peers):
        return []
    names = ", ".join(sorted({p.model for p in others}))
    detail = f"ran on {run.model}; most of this agent's runs use another model ({names}) with other prices"
    return [CostReason(kind="other_model", cost=None, detail=detail)]


def _long_prompt(rates: _Rates, report: ContextReport) -> list[CostReason]:
    extra = sum(rates.of(k) * getattr(rates.long, k) for k in KINDS) * (LONG_TIMES - 1)
    if not extra:
        return []
    turns = [t for s in report.sessions for t in s.turns]
    long = sum(1 for t in turns if t.context_tokens > LONG_PROMPT)
    detail = (
        f"{long} of {len(turns)} turns sent a prompt over {LONG_PROMPT // 1000}k tokens, where this model"
        f" costs {LONG_TIMES}× as much; a session kept under that size avoids it"
    )
    return [CostReason(kind="long_prompt", cost=_fmt(extra), detail=detail)]


def _big_cost(read: ToolRead, rates: _Rates) -> float:
    return read.tokens * rates.cache_write + read.resent_tokens * rates.cache_read


def _big_results(report: ContextReport, rates: _Rates) -> list[ToolRead]:
    ranked = sorted(
        (r for r in report.top_reads if r.tokens), key=lambda r: _big_cost(r, rates), reverse=True
    )
    return ranked[:BIG_RESULTS]


def _transcript_reasons(facts: RunFacts, rates: _Rates) -> list[CostReason]:
    report = facts.report
    if report is None:
        return []
    out = _long_prompt(rates, report)
    if facts.missed:
        tokens = sum(n for n, _ in facts.missed)
        worst = max(facts.missed)[1]
        cost = _fmt(tokens * (rates.cache_write - rates.cache_read))
        detail = (
            f"{len(facts.missed)} turns wrote {_short(tokens)} tokens to the cache again; largest: {worst}"
        )
        out.append(CostReason(kind="cache_missed", cost=cost, detail=detail))
    later = report.sessions[1:]
    if later:
        tokens = sum(s.first_context_tokens for s in later)
        written = sum(s.turns[0].cache_write_tokens for s in later if s.turns)
        cost = _fmt(written * rates.cache_write + max(tokens - written, 0) * rates.cache_read)
        detail = (
            f"{len(later)} more sessions in the run each started with the fixed prompt ({_short(tokens)})"
        )
        out.append(CostReason(kind="extra_sessions", cost=cost, detail=detail))
    big = _big_results(report, rates)
    if big:
        names = "; ".join(
            f"{r.tool} {r.target[:80]} ({_short(r.tokens)} × {r.resent_turns} turns)" for r in big[:3]
        )
        cost = _fmt(sum(_big_cost(r, rates) for r in big))
        detail = f"its {len(big)} dearest tool results, sent once and kept for every later turn: {names}"
        out.append(CostReason(kind="big_results", cost=cost, detail=detail))
    return out


def _before(run: Run, runs: list[Run]) -> Run | None:
    if run.ticket is None and run.requirement is None:
        return None
    earlier = [
        r
        for r in runs
        if (r.ticket, r.requirement) == (run.ticket, run.requirement) and r.created_at < run.created_at
    ]
    return max(earlier, key=lambda r: r.created_at, default=None)


def _clip(text: str | None) -> str:
    return " ".join((text or "").split())[:NOTE_CHARS]


def _started_after(run: Run, runs: list[Run]) -> str | None:
    prev = _before(run, runs)
    if prev is None:
        return None
    state = f", ticket {prev.end_status}" if prev.end_status else ""
    said = _clip(prev.error or prev.output)
    return f"{prev.agent} attempt {prev.attempt} ({prev.status}{state})" + (f": {said}" if said else "")


def _run_reasons(run: Run) -> list[CostReason]:
    out = []
    if run.status in ("failed", "interrupted"):
        detail = (
            f"the run did not finish ({_clip(run.error) or run.status}); its whole cost bought nothing kept"
        )
        out.append(CostReason(kind="did_not_finish", cost=run.cost, detail=detail))
    if run.attempt > 1:
        detail = f"attempt {run.attempt} of this agent on the same work: the cost of doing it again"
        out.append(CostReason(kind="repeat_run", cost=run.cost, detail=detail))
    return out


def _worth_it(reason: CostReason, run: Run) -> bool:
    return reason.cost is None or usd(reason.cost) >= MIN_REASON * usd(run.cost)


def _usual(run: Run, peers: list[Run]) -> float | None:
    costs = [usd(p.cost) for p in peers]
    return median(costs) if len(costs) >= MIN_PEERS else None


def _peers(run: Run, history: dict[str, list[Run]]) -> list[Run]:
    return [
        p
        for p in history.get(run.agent, [])
        if p.id != run.id and p.status == "succeeded" and usd(p.cost) > 0
    ]


def _costly(facts: RunFacts, runs: list[Run], history: dict[str, list[Run]], total: float) -> CostlyRun:
    run, peers = facts.run, _peers(facts.run, history)
    rates = _rates(run, _tokens(run), facts.report)
    usual = _usual(run, peers)
    reasons = [
        *_run_reasons(run),
        *_above_usual(run, rates, peers),
        *_other_model(run, peers),
        *_transcript_reasons(facts, rates),
    ]
    return CostlyRun(
        run_id=run.id,
        agent=run.agent,
        ticket=run.ticket,
        attempt=run.attempt,
        status=run.status,
        model=run.model,
        cost=run.cost or "0",
        share=round(usd(run.cost) / total, 4),
        usual_cost=None if usual is None else _fmt(usual),
        times_usual=round(usd(run.cost) / usual, 1) if usual else None,
        parts=_parts(run, rates),
        reasons=sorted((r for r in reasons if _worth_it(r, run)), key=lambda r: usd(r.cost), reverse=True),
        started_after=_started_after(run, runs),
        note=_clip(run.note) or None,
        big_results=_big_results(facts.report, rates) if facts.report else [],
    )


def costly_runs(items: list[RunFacts], history: dict[str, list[Run]]) -> list[CostlyRun]:
    """The scope's high-cost runs, dearest first: those that together make half its cost, and those far
    above their agent's usual cost (`history`: the project's runs per agent)."""
    runs = [f.run for f in items]
    total = sum(usd(r.cost) for r in runs)
    if total <= 0:
        return []
    found: list[RunFacts] = []
    covered = 0.0
    for facts in sorted(items, key=lambda f: usd(f.run.cost), reverse=True):
        cost = usd(facts.run.cost)
        usual = _usual(facts.run, _peers(facts.run, history))
        unusual = bool(usual) and cost >= TIMES_USUAL * (usual or 0) and cost >= MIN_SHARE * total
        if covered < COVER * total or unusual:
            found.append(facts)
        covered += cost
    return [_costly(f, runs, history, total) for f in found[:MAX_COSTLY]]
