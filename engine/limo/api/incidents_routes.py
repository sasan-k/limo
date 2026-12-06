from fastapi import APIRouter

from limo.incidents.audit import ResolverAuditor
from limo.incidents.models import Incident, ResolverAudit
from limo.runner.service import RunnerService


def incidents_router(runner: RunnerService, auditor: ResolverAuditor) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{name}/incidents", response_model=list[Incident])
    def list_incidents(name: str) -> list[Incident]:
        return runner.incidents(name)

    @router.get("/api/projects/{name}/resolver-audit", response_model=list[ResolverAudit])
    def resolver_audit(name: str, ticket: str | None = None) -> list[ResolverAudit]:
        """Every incident newest first (or one ticket's): why, who sent it, what the resolver did, result."""
        return auditor.entries(name, ticket)

    return router
