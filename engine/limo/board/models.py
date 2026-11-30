from pydantic import BaseModel

REQUIREMENT_PATTERN = r"^[A-Za-z0-9._-]+$"
REQUIREMENT_MAX_LENGTH = 100
TEXT_MAX_LENGTH = 200


class BoardTicket(BaseModel):
    id: str
    title: str
    status: str
    depends_on: list[str]
    build_tries: int
    plan_tries: int


class BoardFeature(BaseModel):
    name: str
    tickets: list[BoardTicket]


class Board(BaseModel):
    project: str
    statuses: list[str]
    requirements: list[str]
    features: list[BoardFeature]
