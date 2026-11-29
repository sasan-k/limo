from limo.approvals.models import Approval
from limo.approvals.repo import ApprovalRepo
from limo.common.errors import NotFound
from limo.projects.repo import ProjectRepo


class ApprovalService:
    def __init__(self, repo: ApprovalRepo, projects: ProjectRepo) -> None:
        self._repo = repo
        self._projects = projects

    def pending(self, project_name: str, feature: str, ticket: str) -> Approval:
        project = self._projects.get_by_name(project_name)
        if project is None:
            raise NotFound("project_not_found", f"project {project_name} not found")
        approval = self._repo.pending(project.id, feature, ticket)
        if approval is None:
            raise NotFound("approval_not_found", f"{ticket} is not awaiting approval")
        return approval
