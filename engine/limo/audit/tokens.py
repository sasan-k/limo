"""Token audit of a ticket or requirement: its high-cost runs and why, where its runs' tokens went, which
turns re-wrote the cache and why, what was sent for nothing, and what cannot be told. Rules only (no
model); the auditor agent reads this as its starting point (limo.audit.digest)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from limo.agents.models import Run, ToolCall
from limo.audit.analysis import CHARS_PER_TOKEN, ContextReport, SessionContext, ToolShare, TurnPoint
from limo.audit.costly import CostlyRun, RunFacts, costly_runs
from limo.cost.models import TokenCounts

MIN_CACHED = 1024  # the smallest prompt part the API caches: a smaller miss is noise
TTL_5M_S = 300
TTL_1H_S = 3600
LARGE_READ = 5000  # tokens: a tool result this big, kept for the rest of a session, is worth a look
HIDDEN_FIXED = 2000  # tokens of a first turn that the skill, tool specs and task do not explain

RefreshCause = Literal["session_start", "expired", "prefix_changed"]
WasteKind = Literal[
    "repeat_read", "large_result", "cut_output", "failed_call", "new_session", "hidden_fixed", "failed_run"
]


class AuditTurn(TurnPoint):
    session: int
    gap_s: float | None  # seconds since the session's previous answer
    missed_cache: int  # tokens of the previous turn's prompt not read from the cache this turn


class RunAudit(BaseModel):
    run_id: str
    agent: str
    ticket: str | None
    requirement: str | None
    args: str | None
    attempt: int
    status: str
    model: str
    created_at: str
    cost: str | None
    tokens: TokenCounts
    transcript: bool  # per-turn detail known
    sessions: int
    turns: int
    sent_tokens: int  # sum of every turn's prompt (transcript only)
    fixed_tokens: int  # first turn of each session: skill, tool specs, task, preloads
    tool_calls: int
    failed_calls: int
    tools: list[ToolShare]  # from the transcript (with sizes) or else the run's tool log (calls only)
    turn_rows: list[AuditTurn]


class CacheRefresh(BaseModel):
    run_id: str
    agent: str
    session: int
    turn: int
    at: str | None
    tokens: int  # written to the cache again
    cause: RefreshCause
    detail: str


class WasteItem(BaseModel):
    kind: WasteKind
    run_id: str | None
    agent: str
    target: str
    tokens: int  # estimated tokens that could have been avoided
    detail: str


class AgentShare(BaseModel):
    agent: str
    runs: int
    tokens: TokenCounts
    cost: str


class TokenAudit(BaseModel):
    scope: str  # TKT-n or RQ-n
    costly: list[CostlyRun]  # the high-cost runs, dearest first, each with its reasons
    runs: list[RunAudit]
    totals: TokenCounts
    cost: str
    by_agent: list[AgentShare]
    by_tool: list[ToolShare]
    refreshes: list[CacheRefresh]
    waste: list[WasteItem]
    unknowns: list[str]  # what this audit cannot tell, and why


def _seconds(a: str | None, b: str | None) -> float | None:
    if a is None or b is None:
        return None
    try:
        return (
            datetime.fromisoformat(b.replace("Z", "+00:00"))
            - datetime.fromisoformat(a.replace("Z", "+00:00"))
        ).total_seconds()
    except ValueError:
        return None


def _turn_rows(session: SessionContext) -> list[AuditTurn]:
    rows: list[AuditTurn] = []
    prev: TurnPoint | None = None
    for t in session.turns:
        missed = (
            max(prev.context_tokens - t.cache_read_tokens, 0) if prev is not None else t.cache_write_tokens
        )
        gap = _seconds(prev.at, t.at) if prev is not None else None
        rows.append(AuditTurn(**t.model_dump(), session=session.session, gap_s=gap, missed_cache=missed))
        prev = t
    return rows


def _refresh(run: Run, row: AuditTurn, prev: AuditTurn | None) -> CacheRefresh | None:
    if row.missed_cache < MIN_CACHED:
        return None

    def found(tokens: int, cause: RefreshCause, detail: str) -> CacheRefresh:
        return CacheRefresh(
            run_id=run.id,
            agent=run.agent,
            session=row.session,
            turn=row.turn,
            at=row.at,
            tokens=tokens,
            cause=cause,
            detail=detail,
        )

    if prev is None:
        why = "the first turn writes the whole prompt (skill, tools, task, preloads) to the cache"
        if row.session > 1:
            why = f"session {row.session} of the run starts fresh and writes its whole prompt again"
        return found(row.cache_write_tokens, "session_start", why)
    ttl = TTL_1H_S if prev.cache_write_1h_tokens or row.cache_write_1h_tokens else TTL_5M_S
    slow = ", ".join(prev.tools) or "the model's own answer"
    if row.gap_s is not None and row.gap_s > ttl:
        lasts = f"cache lasts {ttl // 60} min"
        return found(
            row.missed_cache,
            "expired",
            f"{row.gap_s / 60:.0f} min since the previous turn ({lasts}); waited on: {slow}",
        )
    when = "no time recorded" if row.gap_s is None else f"{row.gap_s:.0f} s after the previous turn"
    detail = (
        f"{row.missed_cache} tokens of the previous prompt were not read from the cache ({when}): an earlier "
        "part of the prompt changed, or the cache was evicted; the usage numbers cannot tell which"
    )
    return found(row.missed_cache, "prefix_changed", detail)


def _refreshes(run: Run, rows: list[AuditTurn]) -> list[CacheRefresh]:
    out: list[CacheRefresh] = []
    prev: AuditTurn | None = None
    for row in rows:
        found = _refresh(run, row, prev if prev is not None and prev.session == row.session else None)
        if found is not None:
            out.append(found)
        prev = row
    return out


def _log_tools(calls: list[ToolCall]) -> list[ToolShare]:
    """Tools of a run with no transcript: from its tool log, calls only (no sizes)."""
    shares: dict[str, ToolShare] = {}
    for c in calls:
        if c.name in ("window", "preload"):
            continue
        s = shares.setdefault(c.name, ToolShare(tool=c.name, calls=0, chars=0, resent_tokens=0))
        s.calls += 1
    return sorted(shares.values(), key=lambda s: s.calls, reverse=True)


def _waste(run: Run, report: ContextReport, rows: list[AuditTurn]) -> list[WasteItem]:
    items: list[WasteItem] = []
    w = {"run_id": run.id, "agent": run.agent}
    for r in report.repeats:
        tokens = (r.chars // CHARS_PER_TOKEN) * (r.count - 1) // r.count
        detail = f"read {r.count}× in this run; every copy after the first stays in the context too"
        items.append(
            WasteItem(**w, kind="repeat_read", target=f"{r.tool} {r.target}", tokens=tokens, detail=detail)
        )
    for read in report.top_reads:
        target = f"{read.tool} {read.target}"
        if read.cut:
            detail = "the output was too long and was cut; a narrower command would have sent less"
            items.append(WasteItem(**w, kind="cut_output", target=target, tokens=read.tokens, detail=detail))
        elif read.tokens >= LARGE_READ:
            detail = (
                f"≈{read.tokens} tokens at turn {read.turn}, re-sent on {read.resent_turns} later turns"
                " (cache reads); a line range or a narrower search would shrink it"
            )
            items.append(
                WasteItem(**w, kind="large_result", target=target, tokens=read.resent_tokens, detail=detail)
            )
    for s in report.sessions:
        explained = (s.system_prompt_chars + s.tools_chars + s.task_chars) // CHARS_PER_TOKEN
        hidden = s.first_context_tokens - explained
        if hidden >= HIDDEN_FIXED:
            detail = (
                f"the first turn sent {s.first_context_tokens} tokens; the skill, tool specs and task explain"
                f" ≈{explained}; the rest is preloaded files or what the CLI adds itself"
            )
            items.append(
                WasteItem(
                    **w, kind="hidden_fixed", target=f"session {s.session}", tokens=hidden, detail=detail
                )
            )
    firsts = [r for r in rows if r.turn == 1 and r.session > 1]
    if firsts:
        tokens = sum(r.context_tokens for r in firsts)
        detail = f"{len(firsts)} more sessions each sent the fixed prompt again (build windows)"
        items.append(WasteItem(**w, kind="new_session", target="build windows", tokens=tokens, detail=detail))
    return items


def _failed_calls(run: Run, calls: list[ToolCall], rows: list[AuditTurn]) -> list[WasteItem]:
    failed = [c for c in calls if c.status != "ok"]
    if not failed:
        return []
    per_turn = sum(r.context_tokens for r in rows) // len(rows) if rows else 0
    names = "; ".join(" ".join(f"{c.name} {c.target}: {c.summary}".split())[:160] for c in failed[:5])
    detail = (
        f"{len(failed)} tool calls failed or were refused; each costs a turn (≈ one prompt) to recover."
        f" {names}"
    )
    return [
        WasteItem(
            kind="failed_call",
            run_id=run.id,
            agent=run.agent,
            target=f"{len(failed)} calls",
            tokens=per_turn * len(failed),
            detail=detail,
        )
    ]


def _total(t: TokenCounts) -> int:
    return t.input + t.output + t.cache_read + t.cache_write


def _add(a: TokenCounts, b: TokenCounts) -> TokenCounts:
    return TokenCounts(
        input=a.input + b.input,
        output=a.output + b.output,
        cache_read=a.cache_read + b.cache_read,
        cache_write=a.cache_write + b.cache_write,
    )


def _micros(cost: str | None) -> int:
    try:
        return round(float(cost or 0) * 1_000_000)
    except ValueError:
        return 0


def _usd(micros: int) -> str:
    return f"{micros / 1_000_000:.6f}"


def audit_run(
    run: Run, calls: list[ToolCall], report: ContextReport | None
) -> tuple[RunAudit, list[CacheRefresh], list[WasteItem]]:
    rows = [row for s in report.sessions for row in _turn_rows(s)] if report else []
    tools = report.by_tool if report else _log_tools(calls)
    audit = RunAudit(
        run_id=run.id,
        agent=run.agent,
        ticket=run.ticket,
        requirement=run.requirement,
        args=run.args,
        attempt=run.attempt,
        status=run.status,
        model=run.model,
        created_at=run.created_at,
        cost=run.cost,
        tokens=run.tokens or TokenCounts(input=0, output=0, cache_read=0, cache_write=0),
        transcript=report is not None,
        sessions=len(report.sessions) if report else 0,
        turns=len(rows),
        sent_tokens=report.sent_tokens if report else 0,
        fixed_tokens=sum(s.first_context_tokens for s in report.sessions) if report else 0,
        tool_calls=sum(1 for c in calls if c.name not in ("window", "preload")),
        failed_calls=sum(1 for c in calls if c.status != "ok"),
        tools=tools,
        turn_rows=rows,
    )
    refreshes = _refreshes(run, rows)
    waste = (_waste(run, report, rows) if report else []) + _failed_calls(run, calls, rows)
    if run.status in ("failed", "interrupted") and _total(audit.tokens) > 0:
        why = " ".join((run.error or run.status).split())[:160]
        detail = f"the run did not finish ({why}); what it spent bought nothing that stayed"
        waste.append(
            WasteItem(
                kind="failed_run",
                run_id=run.id,
                agent=run.agent,
                target=f"attempt {run.attempt}",
                tokens=_total(audit.tokens),
                detail=detail,
            )
        )
    return audit, refreshes, waste


def _by_tool(runs: list[RunAudit]) -> list[ToolShare]:
    shares: dict[str, ToolShare] = {}
    for run in runs:
        for t in run.tools:
            s = shares.setdefault(t.tool, ToolShare(tool=t.tool, calls=0, chars=0, resent_tokens=0))
            s.calls += t.calls
            s.chars += t.chars
            s.resent_tokens += t.resent_tokens
    return sorted(shares.values(), key=lambda s: (s.resent_tokens, s.calls), reverse=True)


def _by_agent(runs: list[RunAudit]) -> list[AgentShare]:
    shares: dict[str, tuple[int, TokenCounts, int]] = {}
    for r in runs:
        n, t, m = shares.get(r.agent, (0, TokenCounts(input=0, output=0, cache_read=0, cache_write=0), 0))
        shares[r.agent] = (n + 1, _add(t, r.tokens), m + _micros(r.cost))
    out = [AgentShare(agent=a, runs=n, tokens=t, cost=_usd(m)) for a, (n, t, m) in shares.items()]
    return sorted(out, key=lambda s: _total(s.tokens), reverse=True)


def _unknowns(runs: list[RunAudit], shared: list[str]) -> list[str]:
    notes: list[str] = []
    bare = [r for r in runs if not r.transcript]
    if bare:
        ids = ", ".join(f"{r.agent} {r.run_id[:8]}" for r in bare[:8])
        notes.append(
            f"{len(bare)} of {len(runs)} runs have no transcript ({ids}{'…' if len(bare) > 8 else ''}):"
            " they ran while transcripts were off or were pruned. Only their totals and tool log are known;"
            " their per-turn prompt size, cache refreshes and tool-result sizes cannot be shown."
        )
    if any(r.transcript and any(t.at is None for t in r.turn_rows) for r in runs):
        notes.append(
            "Some turns have no time (older API-backend transcripts): for them an expired cache cannot be"
            " told apart from a changed prompt."
        )
    if any(r.cost and float(r.cost) > 0 for r in runs):
        notes.append(
            "Only a run's whole cost is billed; what each kind of token or cause cost (≈) is that cost split"
            " by the model's price ratios. Causes overlap, so they do not add up."
        )
    if any(r.transcript for r in runs):
        notes.append(
            "Tool-result tokens are estimated from their size (≈4 characters a token); turn totals are the"
            " API's own counts. Output tokens include thinking, which the usage does not split out."
        )
        notes.append(
            "A missed cache read says that the prompt's start did not match the cached one, not which"
            " byte changed; the CLI's own additions to the prompt are not in the transcript and are only"
            " estimated."
        )
    notes.extend(shared)
    notes.append("Ticket summaries (Summarize) are not agent runs and are not counted here.")
    return notes


def build_audit(
    scope: str,
    items: list[tuple[Run, list[ToolCall], ContextReport | None]],
    shared: list[str] | None = None,
    history: dict[str, list[Run]] | None = None,
) -> TokenAudit:
    """`history`: the project's runs per agent, to tell what a run of it usually costs."""
    facts: list[RunFacts] = []
    runs: list[RunAudit] = []
    refreshes: list[CacheRefresh] = []
    waste: list[WasteItem] = []
    for run, calls, report in items:
        audit, found, lost = audit_run(run, calls, report)
        runs.append(audit)
        missed = [(c.tokens, c.detail) for c in found if c.cause != "session_start"]
        facts.append(RunFacts(run, report, missed))
        refreshes += found
        waste += lost
    totals = TokenCounts(input=0, output=0, cache_read=0, cache_write=0)
    for r in runs:
        totals = _add(totals, r.tokens)
    return TokenAudit(
        scope=scope,
        costly=costly_runs(facts, history or {}),
        runs=runs,
        totals=totals,
        cost=_usd(sum(_micros(r.cost) for r in runs)),
        by_agent=_by_agent(runs),
        by_tool=_by_tool(runs),
        refreshes=sorted(refreshes, key=lambda r: r.tokens, reverse=True),
        waste=sorted(waste, key=lambda w: w.tokens, reverse=True),
        unknowns=_unknowns(runs, shared or []),
    )
