from typing import Protocol

from limo.agents.models import Run


class StageGate(Protocol):
    def before_success(self, run: Run) -> None: ...
