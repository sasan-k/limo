"""The files an auditor run starts from, under `work/audits/<scope>/`: `digest.md` (the rules-based audit,
preloaded), `runs/<agent>-<run>.md` (every turn of one run: prompt size, cache, gap, tools called) and
`skills/<agent>.md` (the prompt each agent ran with). The auditor writes `report.md` there."""

import shutil
from pathlib import Path

from limo.audit.costly import KIND_WORDS, CostlyRun, usd
from limo.audit.tokens import RunAudit, TokenAudit
from limo.requirements.paths import WORK

REPORT_FILE = "report.md"
DIGEST_FILE = "digest.md"


def audit_rel(scope: str) -> str:
    return f"{WORK}/audits/{scope}"


def run_file(run: RunAudit) -> str:
    return f"runs/{run.agent}-{run.run_id[:8]}.md"


def _k(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def _run_line(r: RunAudit) -> str:
    t = r.tokens
    where = r.ticket or r.requirement or (r.args or "")
    detail = run_file(r) if r.transcript else "no transcript"
    return (
        f"| {r.agent} | {where} | {r.attempt} | {r.status} | {r.model} | {_k(t.input)} | {_k(t.cache_read)} |"
        f" {_k(t.cache_write)} | {_k(t.output)} | ${r.cost or '0'} | {r.turns} |"
        f" {r.tool_calls} ({r.failed_calls} failed) | {detail} |"
    )


def _pct(part: str | None, whole: str) -> str:
    return f"{100 * usd(part) / usd(whole):.0f}%" if usd(whole) else "?"


def _costly_lines(c: CostlyRun, detail: str) -> list[str]:
    usual = f"{c.times_usual}× its usual ${usd(c.usual_cost):.2f}" if c.usual_cost else "no usual cost known"
    lines = [
        f"### {c.agent} {c.run_id[:8]} {c.ticket or ''} attempt {c.attempt}: ${usd(c.cost):.2f}",
        f"{c.share:.0%} of the total; {usual}; {c.model}; {c.status}; turns: {detail}",
        "- paid for: "
        + " · ".join(
            f"{KIND_WORDS[p.kind]} ≈${usd(p.cost):.2f} ({_pct(p.cost, c.cost)}, {_k(p.tokens)})"
            for p in c.parts
        ),
        *(
            f"- [{r.kind}] "
            + (f"≈${usd(r.cost):.2f} ({_pct(r.cost, c.cost)}) — " if r.cost else "")
            + r.detail
            for r in c.reasons
        ),
    ]
    if c.started_after:
        lines.append(f"- started after: {c.started_after}")
    if c.note:
        lines.append(f"- told: {c.note}")
    lines += [
        f"- big result: turn {b.turn} {b.tool} {b.target[:120]}: {_k(b.tokens)} tokens ×"
        f" {b.resent_turns} later turns"
        for b in c.big_results
    ]
    return [*lines, ""]


def _costly_section(audit: TokenAudit) -> list[str]:
    files = {r.run_id: run_file(r) if r.transcript else "no transcript" for r in audit.runs}
    lines = [line for c in audit.costly for line in _costly_lines(c, files[c.run_id])]
    return ["## High cost runs (dearest first; causes overlap)", *(lines or ["none: no cost recorded", ""])]


def render_digest(audit: TokenAudit) -> str:
    t = audit.totals
    lines = [
        f"# Token audit of {audit.scope} (rules-based)",
        "",
        f"Total: input {_k(t.input)} · cache read {_k(t.cache_read)} · cache write {_k(t.cache_write)} ·"
        f" output {_k(t.output)} · ${audit.cost} over {len(audit.runs)} runs.",
        "",
        *_costly_section(audit),
        "## Runs (oldest first)",
        "| agent | for | attempt | status | model | input | cache read | cache write | output | cost | turns"
        " | tool calls | detail |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        *(_run_line(r) for r in audit.runs),
        "",
        "## By agent",
        *(
            f"- {a.agent}: {a.runs} runs, ${a.cost}, cache read {_k(a.tokens.cache_read)}, cache write"
            f" {_k(a.tokens.cache_write)}, output {_k(a.tokens.output)}"
            for a in audit.by_agent
        ),
        "",
        "## By tool (re-sent = result size × later turns)",
        *(
            f"- {s.tool}: {s.calls} calls, {_k(s.chars // 4)} tokens, re-sent {_k(s.resent_tokens)}"
            for s in audit.by_tool
        ),
        "",
        "## Cache writes beyond new content (largest first)",
        *(
            f"- {c.agent} {c.run_id[:8]} session {c.session} turn {c.turn}: {_k(c.tokens)} — {c.cause}:"
            f" {c.detail}"
            for c in audit.refreshes[:40]
        ),
        "",
        "## Possible waste (estimated tokens, largest first)",
        *(
            f"- [{w.kind}] {w.agent} {(w.run_id or '')[:8]} {w.target}: {_k(w.tokens)} — {w.detail}"
            for w in audit.waste[:40]
        ),
        "",
        "## What this audit cannot tell",
        *(f"- {u}" for u in audit.unknowns),
        "",
    ]
    return "\n".join(lines)


def render_run(r: RunAudit) -> str:
    lines = [
        f"# {r.agent} run {r.run_id} — {r.ticket or r.requirement or r.args or ''}"
        f" attempt {r.attempt}, {r.status}",
        "",
        f"Model {r.model}; {r.sessions} sessions, {r.turns} turns; prompt sent over all turns"
        f" {_k(r.sent_tokens)}; fixed part (first turn of each session) {_k(r.fixed_tokens)}.",
        "",
        "| session | turn | gap s | prompt | uncached | cache read | cache write (1h) | missed cache | output"
        " | tools called |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in r.turn_rows:
        gap = "" if t.gap_s is None else f"{t.gap_s:.0f}"
        tools = "; ".join(x[:120] for x in t.tools) or "(answer)"
        lines.append(
            f"| {t.session} | {t.turn} | {gap} | {_k(t.context_tokens)} | {_k(t.input_tokens)} |"
            f" {_k(t.cache_read_tokens)} | {_k(t.cache_write_tokens)} ({_k(t.cache_write_1h_tokens)}) |"
            f" {_k(t.missed_cache)} | {_k(t.output_tokens)} | {tools} |"
        )
    return "\n".join(lines) + "\n"


def write_bundle(workspace: Path, audit: TokenAudit, skills_dir: Path) -> list[str]:
    """Write the audit's files (replacing an older bundle, keeping its report until the run writes a new
    one); returns the digest's path, relative to the workspace."""
    root = workspace / audit_rel(audit.scope)
    for sub in ("runs", "skills"):
        shutil.rmtree(root / sub, ignore_errors=True)
        (root / sub).mkdir(parents=True, exist_ok=True)
    (root / DIGEST_FILE).write_text(render_digest(audit))
    for r in audit.runs:
        if r.transcript:
            (root / run_file(r)).write_text(render_run(r))
    for agent in sorted({r.agent for r in audit.runs}):
        skill = skills_dir / agent / "SKILL.md"
        if skill.is_file():
            shutil.copyfile(skill, root / "skills" / f"{agent}.md")
    return [f"{audit_rel(audit.scope)}/{DIGEST_FILE}"]
