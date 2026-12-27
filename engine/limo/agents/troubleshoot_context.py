"""What a troubleshooter run starts with and may touch. It works in a view
(`<views>/<project>/troubleshoot-TKT-n/`) of links: `work` (the project's shared work/ dir), `project` (the
project workspace), `ticket` (the ticket's worktree, when it has one), `limo` (Limo's own source) and
`transcripts` (every run's session transcript). The engine writes `work/troubleshoot/TKT-n/records.md`
(everything recorded about the ticket), `host.md` (the MR as the code host shows it now) and `tokens.md`
(the ticket's rules-based token audit) just before the run; all three are in its prompt. It may read all of
the view but secrets and Limo's data dir, run read-only git, query Limo's database read-only, and write only
`diagnosis.md` there."""

import shutil
from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.read_only import read_only_git
from limo.agents.tools import AccessScope
from limo.requirements.paths import WORK
from limo.vcs.worktrees import VIEW_MARKER

RECORDS = "records.md"
HOST = "host.md"
TOKENS = "tokens.md"  # the ticket's rules-based token audit (limo.audit.digest)
DIAGNOSIS = "diagnosis.md"
ARGS_PREFIX = "troubleshoot="

# Limo's source the troubleshooter reads (never `.env` or the data dir `.factory/`)
LIMO_READ = (
    "limo/engine/limo/",
    "limo/engine/tests/",
    "limo/skills/",
    "limo/scripts/",
    "limo/ui/src/",
    "limo/context/",
    "limo/DESIGN.md",
    "limo/ARCHITECTURE.md",
    "limo/README.md",
    "limo/mise.toml",
)


def troubleshoot_rel(ticket: str) -> str:
    return f"{WORK}/troubleshoot/{ticket}"


def troubleshoot_args(ticket: str) -> str:
    return f"{ARGS_PREFIX}{ticket.lower()}"


def args_ticket(args: str | None) -> str | None:
    """`troubleshoot=tkt-12` → TKT-12."""
    raw = args or ""
    return raw.removeprefix(ARGS_PREFIX).upper() if raw.startswith(ARGS_PREFIX) else None


def view_path(views: Path, project: str, ticket: str) -> Path:
    return views / project / f"troubleshoot-{ticket}"


def prepare_view(view: Path, links: dict[str, Path]) -> Path:
    """(Re)build the view: the marker and one link per name to a dir that exists."""
    if view.is_dir():
        shutil.rmtree(view)  # only links and the marker: never follows them
    view.mkdir(parents=True)
    (view / VIEW_MARKER).write_text("troubleshoot view: links to work/, the project, the ticket, limo\n")
    for name, target in links.items():
        if target.is_dir():
            (view / name).symlink_to(target.resolve(), target_is_directory=True)
    return view


def troubleshoot_scope(ticket: str) -> AccessScope:
    folder = troubleshoot_rel(ticket)
    return AccessScope(
        read=(f"{WORK}/", "project/", "ticket/", "transcripts/", *LIMO_READ),
        write=(f"{folder}/{DIAGNOSIS}",),
        commands=("git",),
        hide_secrets=True,
        command_rule=read_only_git,
    )


def troubleshoot_preloads(view: Path, ticket: str) -> list[Preload]:
    folder = troubleshoot_rel(ticket)
    return read_preloads(view, [f"{folder}/{RECORDS}", f"{folder}/{HOST}", f"{folder}/{TOKENS}"])


def troubleshoot_task(ticket: str, view: Path, preloads: list[Preload]) -> str:
    links = sorted(p.name for p in view.iterdir() if p.is_symlink())
    header = (
        f"troubleshoot={ticket}\n"
        f"view links: {', '.join(links)}\n"
        f"write: {troubleshoot_rel(ticket)}/{DIAGNOSIS}"
    )
    return preload_task(header, preloads)
