from fastapi import APIRouter

from limo.projects.models import ApprovalModeBody, Project, ProjectIn
from limo.projects.service import ProjectService


def projects_router(service: ProjectService) -> APIRouter:
    router = APIRouter(prefix="/api/projects")

    @router.post("", status_code=201, response_model=Project)
    def add_project(body: ProjectIn) -> Project:
        return service.add(body)

    @router.get("", response_model=list[Project])
    def list_projects() -> list[Project]:
        return service.list()

    @router.get("/{name}/approval-mode", response_model=ApprovalModeBody)
    def get_approval_mode(name: str) -> ApprovalModeBody:
        return service.approval_mode(name)

    @router.put("/{name}/approval-mode", response_model=ApprovalModeBody)
    def set_approval_mode(name: str, body: ApprovalModeBody) -> ApprovalModeBody:
        return service.set_approval_mode(name, body)

    return router
