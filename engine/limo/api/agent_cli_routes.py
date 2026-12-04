from fastapi import APIRouter

from limo.agents.agent_cli import AgentCliChoice, AgentCliSettings, AgentCliView


def agent_cli_router(agent_cli: AgentCliSettings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/agent-cli", response_model=AgentCliView)
    def get_agent_cli() -> AgentCliView:
        return agent_cli.view()

    @router.put("/api/agent-cli", response_model=AgentCliView)
    def set_agent_cli(body: AgentCliChoice) -> AgentCliView:
        """Saved at once; used from the next agent run. 422 `api_key_not_set` without ANTHROPIC_API_KEY."""
        return agent_cli.set(body)

    return router
