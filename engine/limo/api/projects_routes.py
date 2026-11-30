from fastapi import APIRouter, Response

from limo.projects.admin import ProjectAdmin
from limo.projects.models import (
    ApprovalModeBody,
    ConnectionReport,
    DefaultBranchBody,
    Project,
    ProjectIn,
    SyncResult,
)
from limo.projects.service import ProjectService


def projects_router(service: ProjectService, admin: ProjectAdmin) -> APIRouter:
    router = APIRouter(prefix="/api/projects")

    @router.post("", status_code=201, response_model=Project)
    def add_project(body: ProjectIn) -> Project:
        return service.add(body)

    @router.get("", response_model=list[Project])
    def list_projects() -> list[Project]:
        return service.list()

    @router.delete("/{name}", status_code=204)
    def remove_project(name: str) -> Response:
        admin.remove(name)
        return Response(status_code=204)

    @router.get("/{name}/approval-mode", response_model=ApprovalModeBody)
    def get_approval_mode(name: str) -> ApprovalModeBody:
        return service.approval_mode(name)

    @router.put("/{name}/approval-mode", response_model=ApprovalModeBody)
    def set_approval_mode(name: str, body: ApprovalModeBody) -> ApprovalModeBody:
        return service.set_approval_mode(name, body)

    @router.get("/{name}/connection", response_model=ConnectionReport)
    def check_connection(name: str) -> ConnectionReport:
        return admin.connection(name)

    @router.post("/{name}/sync", response_model=SyncResult)
    def sync_workspace(name: str) -> SyncResult:
        return admin.sync(name)

    @router.put("/{name}/default-branch", response_model=Project)
    def set_default_branch(name: str, body: DefaultBranchBody) -> Project:
        return admin.set_default_branch(name, body)

    return router
