from pathlib import Path

from limo.agents.models import Run
from limo.requirements.paths import incidents_dir
from limo.runner.tickets import TicketState

SEND_BACK = (
    "send-back"  # verify sent the ticket back to Plan: the resolver decides (re-plan, retry build, accept)
)


def trigger_for(
    state: TicketState, latest: Run | None, questions: dict[str, str]
) -> tuple[str, str | None] | None:
    if state.id in questions:
        return ("question", None)
    if (
        state.status == "todo"
        and latest is not None
        and (latest.agent, latest.status) == ("verify", "succeeded")
    ):
        return (SEND_BACK, latest.id)
    if state.status == "blocked":
        return ("blocked", None)
    if latest is not None and latest.status == "interrupted":
        return ("limits", latest.id) if latest.agent == "build" and state.build_tries >= 2 else None
    if latest is not None and latest.status == "failed":
        error = latest.error or ""
        if error == "timeout":
            return ("timeout", latest.id)
        if not error.startswith("budget:"):
            return ("crash", latest.id)
    if latest is not None and latest.agent in ("qa", "docs"):
        return None  # the engine moved the ticket when it succeeded: back here, it was sent to run again
    if latest is not None and latest.status == "succeeded" and latest.ticket_status == state.status:
        return ("no-transition", latest.id)
    return None


def write_bundle(workspace: Path, ticket: str, k: int, lines: list[str]) -> None:
    path = incidents_dir(workspace) / f"{ticket}-{k}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
