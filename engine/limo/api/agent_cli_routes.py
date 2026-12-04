from fastapi import APIRouter

from limo.agents.agent_cli import AgentCliChoice, AgentCliSettings, AgentCliView
from limo.agents.model_list import ModelCatalog, ModelList


def agent_cli_router(agent_cli: AgentCliSettings, catalog: ModelCatalog) -> APIRouter:
    router = APIRouter()

    @router.get("/api/agent-cli", response_model=AgentCliView)
    def get_agent_cli() -> AgentCliView:
        return agent_cli.view()

    @router.put("/api/agent-cli", response_model=AgentCliView)
    def set_agent_cli(body: AgentCliChoice) -> AgentCliView:
        """Saved at once; used from the next agent run. 422 `api_key_not_set` without ANTHROPIC_API_KEY."""
        return agent_cli.set(body)

    @router.get("/api/models", response_model=ModelList)
    def get_models() -> ModelList:
        """The models agents can be set to: the last fetched list, else the built-in one."""
        return catalog.get()

    @router.post("/api/models/refresh", response_model=ModelList)
    def refresh_models() -> ModelList:
        """Fetch <gateway>/v1/models with the agent CLI's credentials and keep it.

        502 `models_fetch_failed`; 422 `api_key_not_set`."""
        return catalog.refresh()

    return router
