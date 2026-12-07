"""What a run is doing right now, for a human checking a run that has gone quiet: its live agent session,
the session's latest events, the tool calls still in flight and the processes it has running. In memory
only: a live view, not a record (the record is tool_calls and the context-audit transcript)."""

import json
import os
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Any

from limo.agents.models import ActivityEvent, InFlightCall, RunProcess, StepState, StoryItem
from limo.agents.story import Story

MAX_EVENTS = 30
MAX_TEXT = 300
MAX_COMMAND = 400
MAX_STORIES = 100  # runs whose story is kept (the latest)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _clip(text: str, limit: int = MAX_TEXT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _brief(value: Any) -> str:
    if isinstance(value, dict):
        if isinstance(value.get("argv"), list):
            return " ".join(str(a) for a in value["argv"])
        for key in ("path", "pattern", "query"):
            if isinstance(value.get(key), str):
                return str(value[key])
    return json.dumps(value, ensure_ascii=False, default=str)


def _blocks(event: dict[str, Any]) -> list[dict[str, Any]]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _assistant_line(block: dict[str, Any]) -> tuple[str, str] | None:
    kind = block.get("type")
    if kind == "text" and str(block.get("text", "")).strip():
        return ("says", _clip(str(block["text"])))
    if kind == "thinking":
        return ("thinks", _clip(str(block.get("thinking") or "…")))
    if kind == "tool_use":
        name = str(block.get("name", "?")).removeprefix("mcp__limo__")
        return ("calls", _clip(f"{name} {_brief(block.get('input'))}"))
    return None


def _result_line(block: dict[str, Any]) -> tuple[str, str] | None:
    if block.get("type") != "tool_result":
        return None
    content = block.get("content")
    text = content if isinstance(content, str) else _brief(content)
    return ("error" if block.get("is_error") else "result", _clip(text, 160))


def summarize(event: dict[str, Any]) -> list[tuple[str, str]]:
    """One `claude -p` stream-json event as (kind, text) lines a human can read; [] for noise."""
    kind = event.get("type")
    if kind == "assistant":
        lines = [line for b in _blocks(event) if (line := _assistant_line(b)) is not None]
        return lines or [("turn", "model replied")]
    if kind == "user":
        return [line for b in _blocks(event) if (line := _result_line(b)) is not None]
    if kind == "system":
        return [("system", str(event.get("subtype", "event")))]
    if kind == "result":
        return [("done", str(event.get("subtype", "result")))]
    return []


@dataclass
class _Live:
    started_at: str
    workspace: Path
    last_event_at: str | None = None
    events: deque[ActivityEvent] = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))
    calls: dict[int, InFlightCall] = field(default_factory=dict)


@dataclass(frozen=True)
class LiveView:
    started_at: str
    last_event_at: str | None
    events: list[ActivityEvent]
    calls: list[InFlightCall]
    processes: list[RunProcess]


class RunActivity:
    """Thread-safe: runs report from worker threads and MCP requests; the API reads a snapshot."""

    def __init__(self, proc_root: Path = Path("/proc")) -> None:
        self._lock = threading.Lock()
        self._live: dict[str, _Live] = {}
        self._ids = count(1)
        self._proc = proc_root
        self._stories: OrderedDict[str, Story] = OrderedDict()

    def session_started(self, run_id: str, workspace: Path) -> None:
        with self._lock:
            self._live[run_id] = _Live(_now(), workspace)

    def session_ended(self, run_id: str) -> None:
        with self._lock:
            self._live.pop(run_id, None)

    def event(self, run_id: str, event: dict[str, Any]) -> None:
        lines = summarize(event)
        at = _now()
        with self._lock:
            story = self._stories.get(run_id)
            if story is None:
                story = self._stories[run_id] = Story()
                while len(self._stories) > MAX_STORIES:
                    self._stories.popitem(last=False)
            story.add(at, event)
            live = self._live.get(run_id)
            if live is None:
                return
            live.last_event_at = at
            for kind, text in lines:
                live.events.append(ActivityEvent(at=at, kind=kind, text=text))

    def tool_started(self, run_id: str, name: str, arguments: dict[str, Any]) -> int:
        call_id = next(self._ids)
        call = InFlightCall(name=name, target=_clip(_brief(arguments), MAX_COMMAND), started_at=_now())
        with self._lock:
            live = self._live.get(run_id)
            if live is not None:
                live.calls[call_id] = call
        return call_id

    def tool_finished(self, run_id: str, call_id: int) -> None:
        with self._lock:
            live = self._live.get(run_id)
            if live is not None:
                live.calls.pop(call_id, None)

    def story(self, run_id: str) -> tuple[list[StoryItem], dict[str, StepState]]:
        """The run's story so far and its steps' states (empty once forgotten or never told)."""
        with self._lock:
            story = self._stories.get(run_id)
            return ([], {}) if story is None else (list(story.items), dict(story.states))

    def view(self, run_id: str) -> LiveView | None:
        with self._lock:
            live = self._live.get(run_id)
            if live is None:
                return None
            events, calls = list(live.events), list(live.calls.values())
            started, last, workspace = live.started_at, live.last_event_at, live.workspace
        return LiveView(started, last, events, calls, self.processes(run_id, workspace))

    def processes(self, run_id: str, workspace: Path) -> list[RunProcess]:
        """The engine's descendant processes that belong to the run: its `claude` session (its MCP config
        is named after the run) and the commands working in its workspace, with their own children.
        Linux only (/proc); [] elsewhere."""
        table = _proc_table(self._proc)
        if not table:
            return []
        children: dict[int, list[int]] = {}
        for pid, p in table.items():
            children.setdefault(p.ppid, []).append(pid)
        ours: set[int] = set()
        stack = list(children.get(os.getpid(), []))
        while stack:
            pid = stack.pop()
            p = table[pid]
            if run_id in p.command or _under(p.cwd, workspace):
                ours.add(pid)
            stack.extend(children.get(pid, []))
        # with everything below a match (pytest under `mise exec`, a test server under pytest)
        below: set[int] = set()
        for pid in ours:
            stack = list(children.get(pid, []))
            while stack:
                child = stack.pop()
                below.add(child)
                stack.extend(children.get(child, []))
        uptime = _uptime(self._proc)
        return [
            RunProcess(
                pid=pid,
                elapsed_s=max(0, int(uptime - table[pid].start_s)),
                command=_clip(table[pid].command, MAX_COMMAND),
            )
            for pid in sorted(ours | below)
        ]


@dataclass(frozen=True)
class _Proc:
    ppid: int
    start_s: float
    command: str
    cwd: Path | None


def _under(path: Path | None, root: Path) -> bool:
    return path is not None and (path == root or root in path.parents)


def _uptime(proc: Path) -> float:
    try:
        return float((proc / "uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def _proc_table(proc: Path) -> dict[int, _Proc]:
    try:
        ticks = os.sysconf("SC_CLK_TCK")
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except (OSError, ValueError, AttributeError):
        return {}
    table: dict[int, _Proc] = {}
    for entry in entries:
        try:
            stat = (entry / "stat").read_text()
            fields = stat[stat.rindex(")") + 2 :].split()
            raw = (entry / "cmdline").read_bytes()
        except (OSError, ValueError):
            continue
        command = raw.replace(b"\0", b" ").decode(errors="replace").strip()
        if not command:
            continue
        try:
            cwd: Path | None = Path(os.readlink(entry / "cwd"))
        except OSError:
            cwd = None
        # stat fields after "(comm) ": state ppid ... starttime is field 22 overall, index 19 here
        table[int(entry.name)] = _Proc(int(fields[1]), int(fields[19]) / ticks, command, cwd)
    return table
