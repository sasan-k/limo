from fastapi import APIRouter, Query

from limo.cards.models import AgentCard, RecentRun
from limo.cards.service import AgentCardService


def cards_router(service: AgentCardService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/agent-cards", response_model=list[AgentCard])
    def list_agent_cards() -> list[AgentCard]:
        return service.list()

    @router.get("/api/agent-runs", response_model=list[RecentRun])
    def list_agent_runs(limit: int = Query(default=100, ge=1, le=500)) -> list[RecentRun]:
        return service.recent_runs(limit)

    return router
