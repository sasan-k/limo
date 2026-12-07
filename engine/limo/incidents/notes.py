"""The note an applied resolver action leaves for the ticket's next stage run: what to change first, then why
(the resolver's reason, its evidence, what the human asked) and where the full diagnosis is."""

from pathlib import Path
from typing import Any

from limo.incidents.models import IncidentRow
from limo.requirements.paths import incidents_dir

_REQUEST = "- human request: "


def _first(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _asked(workspace: Path, row: IncidentRow) -> str:
    """What the human said: their Inbox reply, else the request in the incident bundle (Ask the resolver)."""
    if row.reply:
        return row.reply
    try:
        bundle = (incidents_dir(workspace) / f"{row.ticket}-{row.k}.md").read_text()
    except OSError:
        return ""
    return next((ln.removeprefix(_REQUEST) for ln in bundle.splitlines() if ln.startswith(_REQUEST)), "")


def stage_note(workspace: Path, row: IncidentRow, action: dict[str, Any], change: str) -> str:
    """`change` (a replan's fix or a retry's note) followed by `why:`, `evidence:`, `human asked:` and
    `from:` lines; only the lines that have something to say."""
    lines = [change.strip()]
    if why := _first(action.get("why"), 400):
        lines.append(f"why: {why}")
    if source := _first(action.get("source"), 600):
        lines.append(f"evidence: {source}")
    if reply := _first(_asked(workspace, row), 600):
        lines.append(f"human asked: {reply}")
    files = [f"work/reports/{row.ticket}-resolve-{row.k}.md"]
    if action.get("type") == "replan":
        files.insert(0, f"work/reports/{row.ticket}-replan-{row.k}.md")
    lines.append(f"from: resolver, incident {row.ticket} #{row.k} ({', '.join(files)})")
    return "\n".join(lines)
