import re

from fastapi import APIRouter
from pydantic import BaseModel

from limo.agents.models import Run
from limo.audit.analysis import ContextReport, analyse_file
from limo.audit.recorder import ContextAudit
from limo.audit.service import AuditAnalysis, TokenAuditService
from limo.audit.tokens import TokenAudit
from limo.common.errors import NotFound

_RUN_ID = re.compile(r"^[0-9a-zA-Z-]{1,64}$")


class AuditSwitch(BaseModel):
    enabled: bool


def audit_router(audit: ContextAudit) -> APIRouter:
    router = APIRouter()

    @router.get("/api/context-audit", response_model=AuditSwitch)
    def get_switch() -> AuditSwitch:
        return AuditSwitch(enabled=audit.enabled)

    @router.put("/api/context-audit", response_model=AuditSwitch)
    def set_switch(body: AuditSwitch) -> AuditSwitch:
        audit.set_enabled(body.enabled)
        return AuditSwitch(enabled=audit.enabled)

    @router.get("/api/runs/{run_id}/context", response_model=ContextReport)
    def get_context(run_id: str) -> ContextReport:
        path = audit.path(run_id)
        if not _RUN_ID.match(run_id) or not path.is_file():
            raise NotFound("transcript_not_found", f"no context-audit transcript for run {run_id}")
        return analyse_file(path)

    return router


def token_audit_router(service: TokenAuditService) -> APIRouter:
    """Token audit of a ticket or requirement: the rules-based audit, Analyze (an auditor agent run) and
    the auditor's latest report."""
    router = APIRouter(prefix="/api/projects/{name}/token-audit/{scope}")

    @router.get("", response_model=TokenAudit)
    def get_audit(name: str, scope: str) -> TokenAudit:
        return service.audit(name, scope)

    @router.post("/analysis", status_code=202, response_model=Run)
    def analyze(name: str, scope: str) -> Run:
        return service.start(name, scope)

    @router.get("/analysis", response_model=AuditAnalysis)
    def get_analysis(name: str, scope: str) -> AuditAnalysis:
        return service.analysis(name, scope)

    return router
