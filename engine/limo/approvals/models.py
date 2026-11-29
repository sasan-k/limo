from typing import Literal

from pydantic import BaseModel

Stage = Literal["plan", "build", "verify", "close"]

STAGE_RESULT: dict[str, str] = {"plan": "planned", "build": "built", "verify": "verified", "close": "review"}


class Approval(BaseModel):
    run_id: str
    feature: str
    ticket: str
    stage: Stage
    result_status: str
    created_at: str
