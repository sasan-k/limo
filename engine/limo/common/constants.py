AGENT_NAMES: tuple[str, ...] = (
    "architecture",
    "spec",
    "plan",
    "build",
    "verify",
    "close",
    "resolver",
    "guide",
    "auditor",
    "troubleshooter",
    "triage",
)
EVENT_TYPES: tuple[str, ...] = (
    "run.started",
    "run.updated",
    "run.finished",
    "ticket.changed",
    "incident.opened",
    "cost.updated",
    "prompt.saved",
    "requirement.changed",
)
REQUIREMENT_STATUSES: tuple[str, ...] = ("new", "specifying", "questions", "ticketed", "done", "failed")
TICKET_STATUSES: tuple[str, ...] = (
    "todo",
    "planned",
    "built",
    "verified",
    "review",
    "done",
    "blocked",
    "abandoned",
    "awaiting_approval",
)
