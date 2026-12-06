from pydantic import BaseModel

from limo.artifacts.repo import ArtifactBranch


class ArtifactReview(BaseModel):
    """Where generated artifacts wait for review: their branch, whether it is pushed, and its MR/PR."""

    branch: str
    pushed: bool
    error: str | None  # the last push's failure
    state: str  # open · merged · closed
    mr_number: int | None
    mr_url: str | None


class ReviewNote(BaseModel):
    """A comment on the MR not yet handled by a feedback run."""

    id: str
    body: str


def review_of(record: ArtifactBranch | None) -> ArtifactReview | None:
    if record is None:
        return None
    return ArtifactReview(
        branch=record.branch,
        pushed=record.pushed_at is not None,
        error=record.error,
        state=record.state,
        mr_number=record.mr_number,
        mr_url=record.mr_url,
    )
