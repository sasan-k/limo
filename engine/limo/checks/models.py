from typing import Literal

from pydantic import BaseModel

QaResult = Literal["passed", "failed", "blocked"]


class QaCheck(BaseModel):
    """One thing QA tried on the running change, and the files that show it."""

    title: str
    result: Literal["passed", "failed", "skipped"]
    note: str  # what was seen, in plain words
    scenario: str | None = None
    evidence: list[str] = []


class QaVerdict(BaseModel):
    """`result.json` of a QA round. blocked: the change could not be tried (the app does not start here)."""

    result: QaResult
    summary: str
    checks: list[QaCheck] = []


class QaProof(QaVerdict):
    round: int


class DocsResult(BaseModel):
    """What the Docs agent did to the user guide."""

    result: Literal["updated", "none"]
    summary: str
    files: list[str] = []


class TicketProof(BaseModel):
    """The ticket's latest QA round and user guide change (null until there is one)."""

    qa: QaProof | None = None
    docs: DocsResult | None = None
