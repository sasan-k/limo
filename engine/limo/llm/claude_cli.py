import json
import os
import subprocess
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from limo.llm.ports import CliRequest, CliResult, LlmError, LlmUsage

MAX_ERROR = 500


def build_argv(binary: str, request: CliRequest) -> list[str]:
    """`claude -p` with no user setup, no built-in tools, and only the run's Limo MCP server (ADR-14).
    The task is not here: it goes in on stdin, as Linux caps one argument at 128 KiB."""
    argv = [
        binary,
        "-p",
        "--system-prompt-file",
        str(request.system_prompt_file),
        "--model",
        request.model,
        "--tools",
        "",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--mcp-config",
        str(request.mcp_config_file),
        "--allowedTools",
        "mcp__limo",
        "--permission-mode",
        "dontAsk",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    if request.max_budget_usd is not None:
        argv += ["--max-budget-usd", f"{request.max_budget_usd:.2f}"]
    return argv


def _usage(raw: dict[str, Any]) -> LlmUsage:
    return LlmUsage(
        input_tokens=int(raw.get("input_tokens") or 0),
        output_tokens=int(raw.get("output_tokens") or 0),
        cache_read_tokens=int(raw.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(raw.get("cache_creation_input_tokens") or 0),
    )


def parse_result(event: dict[str, Any]) -> CliResult:
    """Map the final `result` stream-json event to a CliResult."""
    text = str(event.get("result") or "")
    ok = event.get("subtype") == "success" and not event.get("is_error")
    error = None if ok else f"cli: {event.get('subtype', 'error')}: {text[:MAX_ERROR]}"
    cost = round(float(event.get("total_cost_usd") or 0) * 1_000_000)
    return CliResult(ok=ok, text=text, error=error, usage=_usage(event.get("usage") or {}), cost_micros=cost)


class ClaudeCli:
    """AgentCli adapter: runs the local `claude` binary with the login or API key picked (ADR-23)."""

    def __init__(self, binary: str, auth_env: Callable[[], dict[str, str]] = dict) -> None:
        self._binary = binary
        self._auth_env = auth_env  # the login token or API key, by the agent CLI setting (ADR-23)

    def run(self, request: CliRequest, on_event: Callable[[dict[str, Any]], None]) -> CliResult:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")} | self._auth_env()
        if request.tool_timeout_s is not None:
            env["MCP_TOOL_TIMEOUT"] = str(int(request.tool_timeout_s * 1000))
        request.cwd.mkdir(parents=True, exist_ok=True)
        try:
            proc = self._start(request, env)
        except FileNotFoundError as e:
            raise LlmError(
                f"claude CLI not found: {self._binary} ({e}; cwd {request.cwd}; PATH {env['PATH']})"
            ) from e
        except OSError as e:
            raise LlmError(f"claude CLI could not start: {self._binary} ({e})") from e
        errors: list[str] = []
        drain = threading.Thread(target=lambda: errors.extend(proc.stderr or []), daemon=True)
        drain.start()
        timer = threading.Timer(request.timeout_s, proc.kill)
        timer.start()
        try:
            result = self._read(proc, on_event)
            code = proc.wait()
        finally:
            timer.cancel()
        drain.join(timeout=5)
        stderr = "".join(errors)
        if result is not None:
            return result
        reason = "timeout" if code < 0 else (stderr.strip() or f"exit code {code}")
        return CliResult(
            ok=False, text="", error=f"cli: {reason[-MAX_ERROR:]}", usage=LlmUsage(), cost_micros=0
        )

    def _start(self, request: CliRequest, env: dict[str, str]) -> "subprocess.Popen[str]":
        with tempfile.TemporaryFile() as task:  # a file, not a pipe: a long task cannot block the start
            task.write(request.task.encode())
            task.seek(0)
            return subprocess.Popen(
                build_argv(self._binary, request),
                cwd=request.cwd,
                env=env,
                stdin=task,
                start_new_session=True,  # no terminal: its commands cannot stop the engine (SIGTTOU)
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

    @staticmethod
    def _read(proc: "subprocess.Popen[str]", on_event: Callable[[dict[str, Any]], None]) -> CliResult | None:
        result: CliResult | None = None
        for line in proc.stdout or []:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            # the CLI's events carry no time: stamp them on arrival, so an audit sees the gap between turns
            event.setdefault("timestamp", datetime.now(UTC).isoformat())
            on_event(event)
            if event.get("type") == "result":
                result = parse_result(event)
        return result
