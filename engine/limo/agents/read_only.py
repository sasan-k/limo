"""Read-only access for the troubleshooter: SQL on Limo's database that cannot write, and git commands that
only look."""

import sqlite3
from pathlib import Path
from typing import Literal

MAX_ROWS = 200
MAX_CELL = 2_000

_ALLOWED_ACTIONS = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)
_PRAGMAS = frozenset({"table_info", "table_list", "index_list", "index_info", "foreign_key_list"})


def _authorize(action: int, arg1: str | None, *_: object) -> int:
    if action in _ALLOWED_ACTIONS or (action == sqlite3.SQLITE_PRAGMA and arg1 in _PRAGMAS):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _cell(value: object) -> str:
    text = "NULL" if value is None else str(value).replace("\t", " ").replace("\n", "\\n")
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "…[cut]"


def read_only_query(db: Path, sql: str) -> tuple[str, Literal["ok", "error"]]:
    """The rows of one query as tab-separated text, header first; the database is opened read-only and every
    action but reading is denied (no write, ATTACH or PRAGMA that changes anything)."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        conn.set_authorizer(_authorize)
        cur = conn.execute(sql)
        rows = cur.fetchmany(MAX_ROWS + 1)
        names = [d[0] for d in cur.description or ()]
    except sqlite3.Error as e:
        return f"query failed: {e}", "error"
    finally:
        conn.close()
    lines = ["\t".join(names), *("\t".join(_cell(v) for v in row) for row in rows[:MAX_ROWS])]
    if len(rows) > MAX_ROWS:
        lines.append(f"… more than {MAX_ROWS} rows: add a WHERE or LIMIT")
    return "\n".join(lines) if names else "(no rows)", "ok"


GIT_LOOK = frozenset(
    {
        "log",
        "show",
        "diff",
        "status",
        "rev-parse",
        "rev-list",
        "blame",
        "ls-files",
        "ls-tree",
        "merge-base",
        "reflog",
        "describe",
        "shortlog",
        "for-each-ref",
        "cat-file",
        "grep",
    }
)
_GIT_NEVER = ("--no-index", "--output", "--exec", "--ext-diff", "--upload-pack", "--git-dir", "--work-tree")


def _git_dir_ok(path: str) -> bool:
    return not path.startswith("/") and ".." not in path.split("/")


def read_only_git(argv: list[str]) -> str | None:
    """Why a git command is refused (it could change something or reach outside the view), or None: only
    the looking subcommands, `-C <link>` inside the view, no options that write files or run programs."""
    if argv[:1] != ["git"]:
        return None
    args = argv[1:]
    while args[:1] in (["-C"], ["--no-pager"]):
        if args[0] == "-C":
            if len(args) < 2 or not _git_dir_ok(args[1]):
                return "-C takes a path inside the view (project, ticket, limo)"
            args = args[2:]
        else:
            args = args[1:]
    if not args or args[0] not in GIT_LOOK:
        return f"only git {', '.join(sorted(GIT_LOOK))}"
    if args[0] == "reflog" and len(args) > 1 and args[1] in ("delete", "expire"):
        return "reflog only shows"
    if any(a.startswith(_GIT_NEVER) or a == "-c" or a == "-o" for a in args[1:]):
        return "no options that write files, run programs or point git elsewhere"
    return None


FX_LOOK = frozenset({"status", "tickets", "board", "ready", "trace-check", "map-check"})


def read_only_look(argv: list[str]) -> str | None:
    """Why a resolver command is refused, or None: git's looking subcommands, and fx's reading ones."""
    if argv[:1] == ["fx"]:
        if len(argv) < 2 or argv[1] not in FX_LOOK:
            return f"only fx {', '.join(sorted(FX_LOOK))}: your action moves the ticket, not fx set"
        return None
    return read_only_git(argv)
