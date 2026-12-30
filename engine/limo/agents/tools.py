import base64
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from limo.agents.allowlists import ALLOWLISTS
from limo.agents.read_only import read_only_query
from limo.executor.ports import Executor, ExecutorError
from limo.vcs.views import VIEW_MARKER

MAX_TEXT = 20_000
MAX_LIST = 200
MAX_MATCHES = 50
MAX_LINE = 200  # chars per grep match line; results stay in the agent's context every later turn
MAX_WRITE = 1_000_000
MAX_STDERR = 2_000
MAX_FAILED_STDOUT = 3_000  # tail of stdout on failure: pytest, mypy and tsc print their findings there
# a command's output stays in the context every later turn: keep its head (grep hits, file starts) and its
# tail (test summaries) and say how to narrow it
MAX_COMMAND_HEAD = 3_000
MAX_COMMAND_TAIL = 1_000
# Records for humans that agents do not read (decisions live as rules in the snapshot); writes are allowed.
NEVER_READ = ("context/adr/",)
# Agents with full control: they read ADRs too, and their file tools take any path (linked dirs such as
# node_modules, tool installs, absolute paths), not only the workspace's own files.
FULL_CONTROL = frozenset({"build"})


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    schema = {"type": "object", "properties": properties, "required": required}
    return {"name": name, "description": description, "input_schema": schema}


_STR = {"type": "string"}
_INT = {"type": "integer"}

TOOL_SPECS: dict[str, dict[str, Any]] = {
    "read_file": _tool(
        "read_file",
        "Read a text file in the workspace (an image file - png, jpg, gif, webp - is shown to you as the"
        " picture). A partial read starts with a `[path: lines a-b of n]` line.",
        {"path": _STR, "start_line": _INT, "end_line": _INT},
        ["path"],
    ),
    "list_files": _tool("list_files", "List a workspace directory.", {"path": _STR}, ["path"]),
    "grep": _tool(
        "grep", "Search workspace files for a Python regex.", {"pattern": _STR, "path": _STR}, ["pattern"]
    ),
    "read_ref": _tool(
        "read_ref", "Read a reference file of the agent's skill directory.", {"path": _STR}, ["path"]
    ),
    "write_file": _tool(
        "write_file",
        "Write a whole text file (new, or replacing everything in it). To change part of an existing file use"
        " edit_file: write_file drops whatever its content leaves out.",
        {"path": _STR, "content": _STR},
        ["path", "content"],
    ),
    "edit_file": _tool(
        "edit_file",
        "Change part of an existing text file: replace old_text (exact, including indentation; it must occur"
        " once unless replace_all) with new_text. The rest of the file stays as it is.",
        {"path": _STR, "old_text": _STR, "new_text": _STR, "replace_all": {"type": "boolean"}},
        ["path", "old_text", "new_text"],
    ),
    "run_command": _tool(
        "run_command",
        "Run a command given as an argv list (no shell) in the workspace.",
        {"argv": {"type": "array", "items": _STR}},
        ["argv"],
    ),
    "host_query": _tool(
        "host_query",
        "Read the ticket's MR on the code host now: `mr` (state, approval, head, pipeline and its failed"
        " jobs, auto-merge, comments asking for changes, and the worktree against the MR) or `comments`"
        " (every comment on the MR, oldest first, with its author and the line it points to).",
        {"query": {"type": "string", "enum": ["mr", "comments"]}},
        ["query"],
    ),
    "db_query": _tool(
        "db_query",
        "Run one read-only SQL query (SQLite) on Limo's own database and get the rows as tab-separated"
        " text (at most 200 rows). `SELECT name, sql FROM sqlite_master` lists the tables.",
        {"sql": _STR},
        ["sql"],
    ),
}


# (project, ticket, query) → the ticket's MR as the code host shows it now, as text
HostView = Callable[[str, str, str], str]

PYTHONS = frozenset({"python", "python3"})


def factory_fx(argv: list[str]) -> list[str]:
    """A project's own copy of fx (`scripts/fx.py`, `python3 scripts/fx.py`, ...) runs as the factory's `fx`:
    the copy may be from an older factory and not know the current work/ layout."""
    start = 1 if argv and argv[0] in PYTHONS else 0
    if len(argv) > start and argv[start] != "fx" and Path(argv[start]).name in ("fx", "fx.py"):
        return ["fx", *argv[start + 1 :]]
    return argv


@dataclass(frozen=True)
class AccessScope:
    """Paths (workspace-relative; a trailing `/` means the whole directory) an agent may read and write,
    and the commands it may run. Enforced by the tools, not just asked for in the prompt."""

    read: tuple[str, ...] | None  # None: the whole workspace
    write: tuple[str, ...]
    commands: tuple[str, ...] | None  # None: any command
    write_suffixes: tuple[str, ...] = ()  # files anywhere with these endings are writable too (`.md`)
    never_write: tuple[str, ...] = ()  # where `write_suffixes` does not count (`write` still does)
    read_adrs: bool = False  # the ADR records (hidden from every agent but one fixing its own)
    hide_secrets: bool = False  # never `.env`, keys or credentials files, wherever they are
    command_rule: Callable[[list[str]], str | None] | None = (
        None  # why an allowed command is refused, or None
    )

    def can_read(self, rel: str) -> bool:
        return self.read is None or _under(rel, self.read)

    def can_write(self, rel: str) -> bool:
        by_suffix = bool(self.write_suffixes) and rel.endswith(self.write_suffixes)
        return _under(rel, self.write) or (by_suffix and not _under(rel, self.never_write))

    def can_run(self, command: str) -> bool:
        return self.commands is None or command in self.commands

    def can_list(self, rel: str) -> bool:
        """A readable dir, or a parent of one (so the agent can find its way down)."""
        if self.can_read(rel):
            return True
        return any(p.startswith(f"{rel.rstrip('/')}/") for p in self.read or () if rel != ".")


def _under(rel: str, prefixes: tuple[str, ...]) -> bool:
    return any(rel == p.rstrip("/") or (p.endswith("/") and rel.startswith(p)) for p in prefixes)


@dataclass(frozen=True)
class ToolContext:
    agent: str
    workspace: Path
    agent_dir: Path
    readable: dict[str, tuple[int, int] | None] | None
    env: dict[str, str]
    scope: AccessScope | None = None
    project: str = ""  # the run's project name (host_query reads its ticket's MR)
    ticket: str | None = None


@dataclass(frozen=True)
class ToolOutcome:
    text: str
    status: Literal["ok", "error", "rejected"]
    target: str
    image: tuple[str, str] | None = None  # (media type, base64) when read_file opened a picture


IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
MAX_IMAGE = 5_000_000  # the model's limit per picture


def _image_outcome(rel: str, path: Path, media: str) -> ToolOutcome:
    data = path.read_bytes()
    if len(data) > MAX_IMAGE:
        return ToolOutcome(f"image too large to view ({len(data)} bytes): {rel}", "error", rel)
    return ToolOutcome(f"[image {rel}]", "ok", rel, (media, base64.b64encode(data).decode()))


SECRET_NAMES = frozenset({".env", ".netrc", ".git-credentials", ".pgpass", "id_rsa", "id_ed25519"})
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx")


def secret_file(rel: str) -> bool:
    """A file that holds secrets by its name: `.env` (and `.env.*`), keys, credentials."""
    name = rel.rstrip("/").rsplit("/", 1)[-1]
    return name in SECRET_NAMES or name.startswith(".env.") or name.endswith(SECRET_SUFFIXES)


def _never_read(ctx: ToolContext, rel: str) -> ToolOutcome | None:
    if ctx.scope is not None and ctx.scope.hide_secrets and secret_file(rel):
        return ToolOutcome(f"read not allowed: {rel} (it may hold secrets)", "rejected", rel)
    if ctx.agent in FULL_CONTROL or (ctx.scope is not None and ctx.scope.read_adrs):
        return None
    if _under(rel, NEVER_READ):
        return ToolOutcome(f"read not allowed: {rel} (ADRs are records for humans)", "rejected", rel)
    return None


class _InvalidInput(Exception):
    pass


def _str(tool_input: dict[str, Any], key: str) -> str:
    value = tool_input.get(key)
    if not isinstance(value, str):
        raise _InvalidInput(f"{key} required")
    return value


def _opt_str(tool_input: dict[str, Any], key: str, default: str) -> str:
    value = tool_input.get(key, default)
    if not isinstance(value, str):
        raise _InvalidInput(f"{key} must be a string")
    return value


def _read_span(tool_input: dict[str, Any], pack: tuple[int, int] | None, total: int) -> tuple[int, int]:
    """The asked lines; with none asked, the context pack's range (else the whole file). An explicit range
    is honoured outside the pack's range too: Build reads further when it must."""
    asked = "start_line" in tool_input or "end_line" in tool_input
    first, last = pack if pack is not None and not asked else (1, total)
    start = max(_opt_int(tool_input, "start_line", first), 1)
    end = min(_opt_int(tool_input, "end_line", last), total)
    return start, max(start, end)


def _opt_int(tool_input: dict[str, Any], key: str, default: int) -> int:
    value = tool_input.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool):
        raise _InvalidInput(f"{key} must be an integer")
    return value


SHARED_WORK = "work"  # in a ticket worktree, a link to the project's shared work/ dir


def _bases(root: Path) -> list[tuple[Path, str]]:
    """Real dirs a path under `root` may resolve into, with the prefix it has under `root`: `root` itself,
    in a plan view each repo link, and the shared work/ dir its `work` link points to (last, so a path in
    work/ is named through it even when a repo link holds it too)."""
    bases = [(root.resolve(), "")]
    if (root / VIEW_MARKER).is_file():
        links = sorted(p for p in root.iterdir() if p.is_symlink() and p.name != SHARED_WORK)
        bases += [(link.resolve(), f"{link.name}/") for link in links]
    link = root / SHARED_WORK
    if link.is_symlink():
        bases.append((link.resolve(), f"{SHARED_WORK}/"))
    return bases


def _confine(root: Path, rel: str) -> Path | None:
    """Resolve `rel` under `root`; None when it escapes `root` (and a worktree's shared work/ dir)."""
    target = (root / rel).resolve()
    return target if any(target.is_relative_to(base) for base, _ in _bases(root)) else None


def _outside(rel: str, label: str) -> ToolOutcome:
    return ToolOutcome(f"path {label}: {rel}", "rejected", rel)


def _locate(ctx: ToolContext, rel: str) -> Path | None:
    """The path a file tool works on: confined to the workspace (`_confine`), except for a full-control agent,
    which may name any path (relative to the workspace, or absolute)."""
    if ctx.agent in FULL_CONTROL:
        return (ctx.workspace / rel).resolve()
    return _confine(ctx.workspace, rel)


def _rel(ctx: ToolContext, path: Path) -> str:
    """Workspace-relative path of a resolved path (from `_locate`); a full-control agent's path outside the
    workspace stays absolute."""
    for base, prefix in reversed(_bases(ctx.workspace)):
        if path.is_relative_to(base):
            rel = path.relative_to(base).as_posix()
            return f"{prefix}{rel}".rstrip("/") if prefix else rel or "."
    if ctx.agent in FULL_CONTROL:
        return path.as_posix()
    raise ValueError(f"{path} is outside the workspace")


def _out_of_scope(scope: AccessScope, rel: str, what: str) -> ToolOutcome:
    allowed = scope.write if what == "write" else scope.read or ()
    return ToolOutcome(f"{what} not allowed: {rel} (allowed: {', '.join(allowed)})", "rejected", rel)


def _grep_name(ctx: ToolContext, file: Path) -> str | None:
    """Workspace-relative name of a file grep may search; None for dirs, .git, hidden ADRs and links out."""
    if not file.is_file():
        return None
    try:
        name = _rel(ctx, file.resolve())
    except ValueError:
        return None
    return None if ".git" in name.split("/") or _never_read(ctx, name) else name


def _grep_lines(file: Path, name: str, regex: re.Pattern[str]) -> list[str]:
    try:
        lines = file.read_text().splitlines()
    except UnicodeDecodeError:
        return []
    return [f"{name}:{n}: {line[:MAX_LINE]}" for n, line in enumerate(lines, 1) if regex.search(line)]


class ToolBox:
    def __init__(
        self, executor: Executor, timeout_s: float, exclusive: str = "", db_path: Path | None = None
    ) -> None:
        """`exclusive`: a regex; run_command calls matching it wait for one another across every run (they
        bind fixed ports, e2e servers, and would collide when tickets build side by side)."""
        self._executor = executor
        self._db_path = db_path
        self._host_view: HostView | None = None
        self._timeout_s = timeout_s
        self._exclusive = re.compile(exclusive) if exclusive else None
        self._exclusive_lock = threading.Lock()
        self._handlers: dict[str, Callable[[ToolContext, dict[str, Any]], ToolOutcome]] = {
            "read_file": self._read_file,
            "list_files": self._list_files,
            "grep": self._grep,
            "read_ref": self._read_ref,
            "write_file": self._write_file,
            "edit_file": self._edit_file,
            "run_command": self._run_command,
            "host_query": self._host_query,
            "db_query": self._db_query,
        }

    def set_host_view(self, view: "HostView") -> None:
        """What host_query answers with (wired once the shipping service exists)."""
        self._host_view = view

    def specs(self, agent: str) -> list[dict[str, Any]]:
        return [TOOL_SPECS[name] for name in ALLOWLISTS[agent]]

    def call(self, ctx: ToolContext, name: str, tool_input: dict[str, Any]) -> ToolOutcome:
        if name not in ALLOWLISTS[ctx.agent]:
            return ToolOutcome(f"tool not allowed: {name}", "rejected", name)
        try:
            outcome = self._handlers[name](ctx, tool_input)
        except _InvalidInput as e:
            outcome = ToolOutcome(f"invalid input: {e}", "error", name)
        return replace(outcome, text=outcome.text[:MAX_TEXT])

    def _read_file(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        rel = _str(tool_input, "path")
        path = _locate(ctx, rel)
        if path is None:
            return _outside(rel, "outside workspace")
        if (hidden := _never_read(ctx, _rel(ctx, path))) is not None:
            return hidden
        outside = ctx.readable is not None and rel not in ctx.readable
        if ctx.scope is not None and not ctx.scope.can_read(_rel(ctx, path)):
            return _out_of_scope(ctx.scope, rel, "read")
        if not path.is_file():
            return ToolOutcome(f"file not found: {rel}", "error", rel)
        if (media := IMAGE_TYPES.get(path.suffix.lower())) is not None:
            return _image_outcome(rel, path, media)
        lines = path.read_text().splitlines(keepends=True)
        pack = ctx.readable.get(rel) if ctx.readable is not None else None
        start, end = _read_span(tool_input, pack, len(lines))
        text = "".join(lines[start - 1 : end])
        if start > 1 or end < len(lines):
            limit = f"; the context pack names lines {pack[0]}-{pack[1]}" if pack else ""
            text = f"[{rel}: lines {start}-{end} of {len(lines)}{limit}]\n{text}"
        if outside:
            text = f"[{rel}: outside the context pack]\n{text}"
        return ToolOutcome(text, "ok", rel)

    def _list_files(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        rel = _str(tool_input, "path")
        path = _locate(ctx, rel)
        if path is None:
            return _outside(rel, "outside workspace")
        if ctx.scope is not None and not ctx.scope.can_list(_rel(ctx, path)):
            return _out_of_scope(ctx.scope, rel, "list")
        if not path.is_dir():
            return ToolOutcome(f"not a directory: {rel}", "error", rel)
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir())
        return ToolOutcome("\n".join(names[:MAX_LIST]), "ok", rel)

    def _grep(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        pattern = _str(tool_input, "pattern")
        rel = _opt_str(tool_input, "path", ".")
        root = _locate(ctx, rel)
        if root is None:
            return _outside(rel, "outside workspace")
        if ctx.scope is not None and not ctx.scope.can_read(_rel(ctx, root)):
            return _out_of_scope(ctx.scope, rel, "grep")
        if (hidden := _never_read(ctx, _rel(ctx, root))) is not None:
            return hidden
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise _InvalidInput(f"pattern is not a valid regex: {e}") from e
        files = [root] if root.is_file() else sorted(root.rglob("*"))
        matches: list[str] = []
        for file in files:
            name = _grep_name(ctx, file)
            if name is not None:
                matches.extend(_grep_lines(file, name, regex))
        shown = matches[:MAX_MATCHES]
        if len(matches) > MAX_MATCHES:
            shown.append(f"... {len(matches) - MAX_MATCHES} more matches; narrow the pattern or path")
        return ToolOutcome("\n".join(shown), "ok", pattern)

    def _read_ref(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        rel = _str(tool_input, "path")
        path = _confine(ctx.agent_dir, rel)
        if path is None:
            return _outside(rel, "outside agent dir")
        if not path.is_file():
            return ToolOutcome(f"file not found: {rel}", "error", rel)
        return ToolOutcome(path.read_text(), "ok", rel)

    def _write_file(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        rel = _str(tool_input, "path")
        content = _str(tool_input, "content")
        path = _locate(ctx, rel)
        if path is None:
            return _outside(rel, "outside workspace")
        if ctx.scope is not None and not ctx.scope.can_write(_rel(ctx, path)):
            return _out_of_scope(ctx.scope, rel, "write")
        if len(content) > MAX_WRITE:
            return ToolOutcome(f"content too large: {rel}", "error", rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return ToolOutcome(f"wrote {rel}", "ok", rel)

    def _edit_file(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        rel = _str(tool_input, "path")
        old = _str(tool_input, "old_text")
        new = _str(tool_input, "new_text")
        every = tool_input.get("replace_all", False)
        if not isinstance(every, bool):
            raise _InvalidInput("replace_all must be a boolean")
        path = _locate(ctx, rel)
        if path is None:
            return _outside(rel, "outside workspace")
        if ctx.scope is not None and not ctx.scope.can_write(_rel(ctx, path)):
            return _out_of_scope(ctx.scope, rel, "write")
        if not path.is_file():
            return ToolOutcome(f"file not found: {rel} (write_file creates a file)", "error", rel)
        if not old:
            raise _InvalidInput("old_text must not be empty")
        text = path.read_text()
        found = text.count(old)
        if found == 0:
            return ToolOutcome(
                f"old_text not found in {rel}: read the file again and copy it exactly", "error", rel
            )
        if found > 1 and not every:
            hint = "add surrounding lines to make it unique, or set replace_all"
            return ToolOutcome(f"old_text occurs {found} times in {rel}: {hint}", "error", rel)
        path.write_text(text.replace(old, new))
        return ToolOutcome(
            f"edited {rel} ({found if every else 1} replacement{'s' if every and found > 1 else ''})",
            "ok",
            rel,
        )

    def _run_command(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        argv = tool_input.get("argv")
        if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
            raise _InvalidInput("argv required")
        argv = factory_fx(argv)
        target = " ".join(argv)
        if ctx.scope is not None and (not argv or not ctx.scope.can_run(argv[0])):
            allowed = ", ".join(ctx.scope.commands or ())
            return ToolOutcome(f"command not allowed: {target} (allowed: {allowed})", "rejected", target)
        refused = ctx.scope.command_rule(argv) if ctx.scope and ctx.scope.command_rule else None
        if refused:
            return ToolOutcome(f"command not allowed: {target} ({refused})", "rejected", target)
        if self._exclusive is None or not self._exclusive.search(target):
            return self._execute(ctx, argv, target, self._timeout_s)
        started = time.monotonic()
        if not self._exclusive_lock.acquire(timeout=self._timeout_s / 2):
            text = "command not run: another run is using the e2e test ports; run it again"
            return ToolOutcome(text, "error", target)
        try:
            left = self._timeout_s - (time.monotonic() - started)
            return self._execute(ctx, argv, target, left)
        finally:
            self._exclusive_lock.release()

    def _execute(self, ctx: ToolContext, argv: list[str], target: str, timeout_s: float) -> ToolOutcome:
        try:
            result = self._executor.run(argv, ctx.workspace, timeout_s, env=ctx.env)
        except ExecutorError as e:
            return ToolOutcome(f"command failed: {e}", "error", target)
        if result.code != 0:
            text = f"command failed (exit {result.code}): {_failure_output(result.stdout, result.stderr)}"
            return ToolOutcome(text, "error", target)
        return ToolOutcome(_capped(result.stdout), "ok", target)

    def _host_query(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        query = _str(tool_input, "query")
        if self._host_view is None or ctx.ticket is None:
            return ToolOutcome("no code host here (no ticket, or the engine has none)", "error", query)
        if query not in ("mr", "comments"):
            return ToolOutcome("query is `mr` or `comments`", "error", query)
        try:
            return ToolOutcome(self._host_view(ctx.project, ctx.ticket, query), "ok", query)
        except Exception as e:  # a host or git failure is the agent's to read, never a crashed run
            return ToolOutcome(f"the code host could not be read: {str(e)[:300]}", "error", query)

    def _db_query(self, ctx: ToolContext, tool_input: dict[str, Any]) -> ToolOutcome:
        sql = _str(tool_input, "sql")
        if self._db_path is None:
            return ToolOutcome("no database here", "error", sql[:80])
        return ToolOutcome(*read_only_query(self._db_path, sql), sql[:80])


def _capped(out: str) -> str:
    if len(out) <= MAX_COMMAND_HEAD + MAX_COMMAND_TAIL:
        return out
    cut = len(out) - MAX_COMMAND_HEAD - MAX_COMMAND_TAIL
    note = (
        f"\n… [{cut} chars cut: narrow the command (grep -m/-l, a path, sed -n 'a,bp'), or use read_file"
        " with a line range]\n…"
    )
    return out[:MAX_COMMAND_HEAD] + note + out[-MAX_COMMAND_TAIL:]


def _failure_output(stdout: str, stderr: str) -> str:
    """What a failed command said: the ends of stdout and stderr, where the findings and errors are."""
    out, err = stdout.strip(), stderr.strip()
    parts = [err[-MAX_STDERR:]] if err else []
    if out:
        cut = "…" if len(out) > MAX_FAILED_STDOUT else ""
        parts.append(f"stdout:\n{cut}{out[-MAX_FAILED_STDOUT:]}")
    return "\n".join(parts)
