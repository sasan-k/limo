"""A run's story in plain words, for a human following it: what the agent says, the steps it starts and
passes, the problems it meets and what it tries, its changes outside the plan, and the commands that fail.
Built from the agent's own narration lines (the build skill's `▶ ✅ ⚠ ↪ ⛔` lines) and its tool results;
kept for the whole run (every session of a windowed build), in memory."""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from limo.agents.models import StepState, StoryItem, StoryKind

MAX_ITEMS = 200
MAX_SAYS = 600
MAX_DETAIL = 600

# A narration line: its mark, then optionally the step it is about.
_MARK = re.compile(r"^\s*(▶|✅|⚠️?|↪|⛔)\s*(.*)$")
_STEP = re.compile(r"^(STEP-\d+|final check|doc updates)\b\s*[:—–-]?\s*(.*)$", re.IGNORECASE)
KIND_OF_MARK: dict[str, StoryKind] = {
    "▶": "step",
    "✅": "passed",
    "⚠": "problem",
    "↪": "deviation",
    "⛔": "stopped",
}
STATE_OF_KIND: dict[str, StepState] = {
    "step": "running",
    "passed": "passed",
    "problem": "problem",
    "stopped": "stopped",
}


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _brief(name: str, value: Any) -> str:
    if isinstance(value, dict):
        if isinstance(value.get("argv"), list):
            return " ".join(str(a) for a in value["argv"])
        for key in ("path", "pattern", "query"):
            if isinstance(value.get(key), str):
                return str(value[key])
    return f"{name} {json.dumps(value, ensure_ascii=False, default=str)}"


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content)


def _blocks(event: dict[str, Any]) -> list[dict[str, Any]]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


@dataclass
class Story:
    items: list[StoryItem] = field(default_factory=list)
    states: dict[str, StepState] = field(default_factory=dict)  # step id → how far the run got
    _uses: dict[str, tuple[str, str]] = field(default_factory=dict)  # tool_use id → (tool, what)

    def add(self, at: str, event: dict[str, Any]) -> None:
        kind = event.get("type")
        for block in _blocks(event):
            if kind == "assistant" and block.get("type") == "text":
                self._text(at, str(block.get("text", "")))
            elif kind == "assistant" and block.get("type") == "tool_use":
                name = str(block.get("name", "?")).removeprefix("mcp__limo__")
                self._uses[str(block.get("id", ""))] = (name, _brief(name, block.get("input")))
            elif kind == "user" and block.get("type") == "tool_result" and block.get("is_error"):
                self._failed(at, block)

    def _text(self, at: str, text: str) -> None:
        plain: list[str] = []
        for line in text.splitlines():
            mark = _MARK.match(line)
            if mark is None:
                plain.append(line)
                continue
            kind = KIND_OF_MARK[mark.group(1)[0]]
            rest = mark.group(2).strip()
            step_match = _STEP.match(rest)
            step = None
            if step_match is not None:
                step = step_match.group(1)
                step = step.upper() if step.upper().startswith("STEP-") else step.lower()
                rest = step_match.group(2).strip() or rest
            if step is not None and kind in STATE_OF_KIND:
                self.states[step] = STATE_OF_KIND[kind]
            self._push(StoryItem(at=at, kind=kind, step=step, text=_clip(rest, MAX_SAYS)))
        said = "\n".join(plain).strip()
        if said:
            self._push(StoryItem(at=at, kind="says", text=_clip(said, MAX_SAYS)))

    def _failed(self, at: str, block: dict[str, Any]) -> None:
        name, what = self._uses.get(str(block.get("tool_use_id", "")), ("tool", ""))
        error = _clip(_result_text(block.get("content")), MAX_DETAIL)
        label = f"`{what}` failed" if name == "run_command" else f"{name} {what} failed"
        self._push(StoryItem(at=at, kind="failed", text=label, detail=error))

    def _push(self, item: StoryItem) -> None:
        self.items.append(item)
        if len(self.items) > MAX_ITEMS:
            del self.items[: len(self.items) - MAX_ITEMS]
