from pydantic import BaseModel


class TicketSummary(BaseModel):
    """An AI summary of one ticket's history: what happened, what failed and why, what succeeded."""

    ticket: str
    text: str  # a few markdown bullets
    model: str
    cost: str  # USD
    created_at: str
