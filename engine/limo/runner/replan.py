"""When a ticket that already has a plan is planned again, and what it waits for until then. The runner's own
pick and the text the ticket shows use the same rule (`limiting`)."""

from pydantic import BaseModel

from limo.runner.tickets import TicketState


class PlanWait(BaseModel):
    """What a todo ticket's next plan waits for, in plain words ('': it is not waiting for one)."""

    text: str


def active(state: TicketState) -> bool:
    """Under way: built, verified, in QA or Docs, or in review (its MR open), or planned with a build already
    tried. A planned ticket not yet built waits only for its dependencies and a free run slot."""
    return state.status in ("built", "verified", "qa", "docs", "review") or (
        state.status == "planned" and state.build_tries > 0
    )


def limiting(states: list[TicketState], busy: set[str], started: set[str]) -> set[str]:
    """The tickets (groups) that count toward max_active_tickets, which holds re-plans only: those an agent
    works on or will next. Not one in review (it waits for people, maybe for days) or started by a human."""
    by_human = {s.group for s in states if s.id in started}
    under_way = {s.group for s in states if s.status != "review" and (active(s) or s.id in busy)}
    return under_way - by_human


def wait_text(runs: int, limits: tuple[int, int], others: set[str]) -> str:
    """`runs` under way on every project, `limits` = (agent runs at a time, active tickets), `others`: the
    tickets that hold it (none for one a human started)."""
    slots, max_active = limits
    if runs >= slots:
        return f"Plans again when an agent slot frees up ({runs} of {slots} busy)"
    if len(others) >= max_active:
        names = ", ".join(sorted(others))
        return f"Plans again after {names} (limit: {max_active} under way); Re-plan now skips the wait"
    return "Plans again on the runner's next step"
