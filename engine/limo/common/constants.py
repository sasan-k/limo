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
    "qa",
    "docs",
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
    "qa",
    "docs",
    "review",
    "done",
    "blocked",
    "abandoned",
    "awaiting_approval",
)
