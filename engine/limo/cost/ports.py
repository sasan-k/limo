"""What cost needs to know about requirement documents, without depending on how tickets are stored."""

from dataclasses import dataclass
from typing import Protocol

from limo.projects.models import Project


@dataclass(frozen=True)
class RequirementInfo:
    id: str
    title: str
    status: str


class RequirementIndex(Protocol):
    def ticket_requirements(self, project: Project) -> dict[str, str]:
        """Ticket id → the RQ-n it belongs to."""
        ...

    def requirements(self, project: Project) -> list[RequirementInfo]:
        """Every requirement document of the project, in RQ order."""
        ...
