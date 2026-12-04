import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from limo.agents.agent_cli import AgentCliSettings, ApiTarget
from limo.common.errors import ExternalError
from limo.store.db import connect

MAX_PAGES = 20
MAX_BODY = 2000  # characters of the gateway's reply shown in an error


class ModelOption(BaseModel):
    id: str
    label: str


class ModelList(BaseModel):
    models: list[ModelOption]
    source: Literal["built-in", "fetched"]
    base_url: str | None = None
    fetched_at: str | None = None


BUILT_IN = ModelList(
    source="built-in",
    models=[
        ModelOption(id="claude-opus-5-5", label="Opus 5.5"),
        ModelOption(id="claude-sonnet-5-5", label="Sonnet 5.5"),
        ModelOption(id="claude-haiku-5-5", label="Haiku 5.5"),
        ModelOption(id="claude-fable-5-2", label="Fable 5.2"),
    ],
)


class ModelListRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self) -> ModelList | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT models, base_url, fetched_at FROM model_list WHERE id = 1").fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        models = [ModelOption(**m) for m in json.loads(row["models"])]
        return ModelList(
            models=models, source="fetched", base_url=row["base_url"], fetched_at=row["fetched_at"]
        )

    def set(self, models: list[ModelOption], base_url: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO model_list (id, models, base_url, fetched_at) VALUES (1, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET models = excluded.models, base_url = excluded.base_url,"
                " fetched_at = excluded.fetched_at",
                (json.dumps([m.model_dump() for m in models]), base_url, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()


class ModelCatalog:
    """The models agents can be set to: the last list fetched from the agent CLI's API, else built-in."""

    def __init__(self, repo: ModelListRepo, agent_cli: AgentCliSettings, timeout_s: float) -> None:
        self._repo = repo
        self._agent_cli = agent_cli
        self._timeout_s = timeout_s

    def get(self) -> ModelList:
        return self._repo.get() or BUILT_IN

    def refresh(self) -> ModelList:
        """GET <base>/v1/models (Anthropic, OpenAI or bare-list shape, paged) with the CLI's gateway and
        credentials."""
        target = self._agent_cli.api_target()
        models, last_body = self._fetch(target)
        if not models:
            raise ExternalError(
                "models_fetch_failed",
                f"{target.base_url}/v1/models listed no models; it answered: {last_body}",
            )
        self._repo.set(models, target.base_url)
        return self.get()

    def _fetch(self, target: ApiTarget) -> tuple[list[ModelOption], str]:
        models: list[ModelOption] = []
        params: dict[str, str] = {"limit": "1000"}
        text = ""
        try:
            with httpx.Client(timeout=self._timeout_s, headers=target.headers) as client:
                for _ in range(MAX_PAGES):
                    r = client.get(f"{target.base_url}/v1/models", params=params)
                    r.raise_for_status()
                    text = r.text[:MAX_BODY]
                    body = r.json()
                    models += [m for m in map(_option, _entries(body)) if m is not None]
                    if not isinstance(body, dict) or not body.get("has_more") or not body.get("last_id"):
                        break
                    params["after_id"] = str(body["last_id"])
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:MAX_BODY]
            raise ExternalError(
                "models_fetch_failed", f"{target.base_url}/v1/models: HTTP {e.response.status_code} {detail}"
            ) from e
        except (httpx.HTTPError, ValueError) as e:
            raise ExternalError("models_fetch_failed", f"{target.base_url}/v1/models: {e}; {text}") from e
        return list({m.id: m for m in models}.values()), text


def _entries(body: Any) -> list[Any]:
    """The model entries of a reply: `data` (Anthropic, OpenAI), `models`, a gateway `catalog`, or the reply
    itself as a list."""
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("data", "models"):
            if isinstance(body.get(key), list):
                return list(body[key])
        if isinstance(body.get("catalog"), list):
            return _catalog_models(body["catalog"])
    return []


def _catalog_models(catalog: list[Any]) -> list[Any]:
    """A gateway catalog lists models per tool (`{tool, base_path, models}`): the Claude/Anthropic tools'
    models, since only those work through `claude`; every tool's when none is one."""
    tools = [t for t in catalog if isinstance(t, dict) and isinstance(t.get("models"), list)]
    claude = [t for t in tools if _is_claude_tool(t)]
    return [m for t in claude or tools for m in t["models"]]


def _is_claude_tool(tool: dict[str, Any]) -> bool:
    name = str(tool.get("tool") or "").lower()
    return "claude" in name or "anthropic" in name or str(tool.get("base_path") or "").rstrip("/") == "/v1"


def _option(raw: Any) -> ModelOption | None:
    """One entry: a model id string, or an object with `id`, `model` or `name` (+ `display_name`)."""
    if isinstance(raw, str) and raw:
        return ModelOption(id=raw, label=raw)
    if not isinstance(raw, dict):
        return None
    model_id = next((str(raw[k]) for k in ("id", "model", "name") if raw.get(k)), None)
    if model_id is None:
        return None
    return ModelOption(id=model_id, label=str(raw.get("display_name") or model_id))
