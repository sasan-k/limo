"""What fills a run's context, from its audit transcript. Each turn re-sends the whole history, so a
tool result costs its size once per later turn: `resent_tokens` ranks reads by that real cost."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

CHARS_PER_TOKEN = 4  # rough estimate for tool results; turn sizes come from the API's own usage
_TARGET_KEYS = ("path", "command", "pattern", "query", "ticket")
_MCP_PREFIX = "mcp__limo__"
_SENT = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


class TurnPoint(BaseModel):
    turn: int
    context_tokens: int  # input + cache read + cache write: what the model was sent this turn
    output_tokens: int


class ToolRead(BaseModel):
    session: int
    turn: int
    tool: str
    target: str
    chars: int
    tokens: int  # ≈ chars / 4
    resent_turns: int  # later turns that send it again
    resent_tokens: int


class Repeat(BaseModel):
    tool: str
    target: str
    count: int
    chars: int


class ToolShare(BaseModel):
    tool: str
    calls: int
    chars: int
    resent_tokens: int


class SessionContext(BaseModel):
    session: int
    agent: str
    model: str
    system_prompt_chars: int
    task_chars: int
    tools_chars: int
    first_context_tokens: int  # the fixed part: system prompt, tool specs, task
    turns: list[TurnPoint]


class ContextReport(BaseModel):
    run_id: str
    sent_tokens: int  # sum of every turn's context
    output_tokens: int
    sessions: list[SessionContext]
    top_reads: list[ToolRead]
    repeats: list[Repeat]
    by_tool: list[ToolShare]


@dataclass
class _Session:
    header: dict[str, Any]
    turns: dict[str, TurnPoint] = field(default_factory=dict)  # by message id, in order
    uses: dict[str, tuple[int, str, str]] = field(default_factory=dict)  # tool_use id: turn, tool, target
    results: list[tuple[str, int]] = field(default_factory=list)  # tool_use id, chars
    output_tokens: int | None = None  # the CLI's final count; streamed per-message counts are partial


def _target(raw: object) -> str:
    args = raw if isinstance(raw, dict) else {}
    if isinstance(args.get("argv"), list):
        return " ".join(str(a) for a in args["argv"])
    for key in _TARGET_KEYS:
        if isinstance(args.get(key), str):
            return str(args[key])
    return json.dumps(args, ensure_ascii=False)[:80]


def _chars(content: object) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(str(b.get("text", ""))) for b in content if isinstance(b, dict))
    return 0


def _assistant(s: _Session, message: dict[str, Any]) -> None:
    mid = str(message.get("id") or f"turn-{len(s.turns) + 1}")
    usage = message.get("usage") or {}
    sent = sum(
        int(usage.get(k) or 0)
        for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    )
    turn = s.turns[mid].turn if mid in s.turns else len(s.turns) + 1
    s.turns[mid] = TurnPoint(
        turn=turn, context_tokens=sent, output_tokens=int(usage.get("output_tokens") or 0)
    )
    for block in message.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            tool = str(block.get("name", "")).removeprefix(_MCP_PREFIX)
            s.uses[str(block.get("id"))] = (turn, tool, _target(block.get("input")))


def _user(s: _Session, message: dict[str, Any]) -> None:
    content = message.get("content")
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            s.results.append((str(block.get("tool_use_id")), _chars(block.get("content"))))


def _sessions(lines: Iterable[str]) -> list[_Session]:
    sessions: list[_Session] = []
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type") if isinstance(event, dict) else None
        if kind == "limo.session":
            sessions.append(_Session(event))
        elif sessions and kind == "result" and isinstance(event.get("usage"), dict):
            sessions[-1].output_tokens = int(event["usage"].get("output_tokens") or 0)
        elif sessions and kind in ("assistant", "user") and isinstance(event.get("message"), dict):
            (_assistant if kind == "assistant" else _user)(sessions[-1], event["message"])
    return sessions


def _reads(n: int, s: _Session) -> list[ToolRead]:
    total = len(s.turns)
    reads = []
    for use_id, chars in s.results:
        turn, tool, target = s.uses.get(use_id, (total, "?", "?"))
        tokens = chars // CHARS_PER_TOKEN
        later = max(total - turn, 0)
        reads.append(
            ToolRead(
                session=n,
                turn=turn,
                tool=tool,
                target=target,
                chars=chars,
                tokens=tokens,
                resent_turns=later,
                resent_tokens=tokens * later,
            )
        )
    return reads


def _summary(n: int, s: _Session) -> SessionContext:
    h = s.header
    turns = list(s.turns.values())
    return SessionContext(
        session=n,
        agent=str(h.get("agent", "")),
        model=str(h.get("model", "")),
        system_prompt_chars=int(h.get("system_prompt_chars") or 0),
        task_chars=len(str(h.get("task", ""))),
        tools_chars=int(h.get("tools_chars") or 0),
        first_context_tokens=turns[0].context_tokens if turns else 0,
        turns=turns,
    )


def _repeats(reads: list[ToolRead]) -> list[Repeat]:
    seen: dict[tuple[str, str], list[ToolRead]] = {}
    for r in reads:
        seen.setdefault((r.tool, r.target), []).append(r)
    found = [
        Repeat(tool=t, target=g, count=len(rs), chars=sum(r.chars for r in rs))
        for (t, g), rs in seen.items()
        if len(rs) > 1
    ]
    return sorted(found, key=lambda r: r.chars, reverse=True)


def _by_tool(reads: list[ToolRead]) -> list[ToolShare]:
    shares: dict[str, ToolShare] = {}
    for r in reads:
        s = shares.setdefault(r.tool, ToolShare(tool=r.tool, calls=0, chars=0, resent_tokens=0))
        s.calls += 1
        s.chars += r.chars
        s.resent_tokens += r.resent_tokens
    return sorted(shares.values(), key=lambda s: s.resent_tokens, reverse=True)


def analyse(run_id: str, lines: Iterable[str], top: int = 10) -> ContextReport:
    sessions = _sessions(lines)
    reads = [r for n, s in enumerate(sessions, start=1) for r in _reads(n, s)]
    summaries = [_summary(n, s) for n, s in enumerate(sessions, start=1)]
    turns = [t for s in summaries for t in s.turns]
    return ContextReport(
        run_id=run_id,
        sent_tokens=sum(t.context_tokens for t in turns),
        output_tokens=sum(
            s.output_tokens if s.output_tokens is not None else sum(t.output_tokens for t in s.turns.values())
            for s in sessions
        ),
        sessions=summaries,
        top_reads=sorted(reads, key=lambda r: r.resent_tokens, reverse=True)[:top],
        repeats=_repeats(reads),
        by_tool=_by_tool(reads),
    )


def analyse_file(path: Path, top: int = 10) -> ContextReport:
    with path.open() as f:
        return analyse(path.stem, f, top)
