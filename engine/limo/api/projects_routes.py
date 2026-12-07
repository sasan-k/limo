from fastapi import APIRouter, Response

from limo.projects.admin import ProjectAdmin
from limo.projects.models import (
    ApprovalModeBody,
    AutoMerge,
    AutoMergeBody,
    CommitAuthor,
    CommitAuthorBody,
    ConnectionReport,
    DefaultBranchBody,
    Labels,
    LabelsBody,
    Project,
    ProjectIn,
    Repo,
    RepoCheckIn,
    RepoIn,
    Reviewers,
    ReviewersBody,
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

    @router.post("/check", response_model=ConnectionReport)
    def check_repo(body: RepoCheckIn) -> ConnectionReport:
        return admin.check(body)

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

    return router


def _reviewer_routes(router: APIRouter, admin: ProjectAdmin) -> None:
    @router.get("/{repo}/reviewers", response_model=Reviewers)
    def get_reviewers(name: str, repo: str) -> Reviewers:
        return admin.reviewers(name, repo)

    @router.put("/{repo}/reviewers", response_model=Reviewers)
    def set_reviewers(name: str, repo: str, body: ReviewersBody) -> Reviewers:
        return admin.set_reviewers(name, repo, body)

    @router.get("/{repo}/labels", response_model=Labels)
    def get_labels(name: str, repo: str) -> Labels:
        return admin.labels(name, repo)

    @router.put("/{repo}/labels", response_model=Labels)
    def set_labels(name: str, repo: str, body: LabelsBody) -> Labels:
        return admin.set_labels(name, repo, body)

    @router.get("/{repo}/auto-merge", response_model=AutoMerge)
    def get_auto_merge(name: str, repo: str) -> AutoMerge:
        return admin.auto_merge(name, repo)

    @router.put("/{repo}/auto-merge", response_model=AutoMerge)
    def set_auto_merge(name: str, repo: str, body: AutoMergeBody) -> AutoMerge:
        return admin.set_auto_merge(name, repo, body)


def repos_router(admin: ProjectAdmin) -> APIRouter:
    """A project's repos and each repo's settings (connection check, workspace sync, default branch,
    commit author, reviewers, MR labels, auto-merge)."""
    router = APIRouter(prefix="/api/projects/{name}/repos")

    @router.get("", response_model=list[Repo])
    def list_repos(name: str) -> list[Repo]:
        return admin.list_repos(name)

    @router.post("", status_code=201, response_model=Repo)
    def add_repo(name: str, body: RepoIn) -> Repo:
        return admin.add_repo(name, body)

    @router.delete("/{repo}", status_code=204)
    def remove_repo(name: str, repo: str) -> Response:
        admin.remove_repo(name, repo)
        return Response(status_code=204)

    @router.get("/{repo}/connection", response_model=ConnectionReport)
    def check_connection(name: str, repo: str) -> ConnectionReport:
        return admin.connection(name, repo)

    @router.post("/{repo}/sync", response_model=SyncResult)
    def sync_workspace(name: str, repo: str) -> SyncResult:
        return admin.sync(name, repo)

    @router.put("/{repo}/default-branch", response_model=Repo)
    def set_default_branch(name: str, repo: str, body: DefaultBranchBody) -> Repo:
        return admin.set_default_branch(name, repo, body)

    @router.get("/{repo}/commit-author", response_model=CommitAuthor)
    def get_commit_author(name: str, repo: str) -> CommitAuthor:
        return admin.commit_author(name, repo)

    @router.put("/{repo}/commit-author", response_model=CommitAuthor)
    def set_commit_author(name: str, repo: str, body: CommitAuthorBody) -> CommitAuthor:
        return admin.set_commit_author(name, repo, body)

    _reviewer_routes(router, admin)
    return router
