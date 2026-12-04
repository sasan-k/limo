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
        """GET <base>/v1/models (Anthropic or OpenAI shape, paged) with the CLI's gateway and credentials."""
        target = self._agent_cli.api_target()
        models = self._fetch(target)
        if not models:
            raise ExternalError("models_fetch_failed", f"{target.base_url}/v1/models listed no models")
        self._repo.set(models, target.base_url)
        return self.get()

    def _fetch(self, target: ApiTarget) -> list[ModelOption]:
        models: list[ModelOption] = []
        params: dict[str, str] = {"limit": "1000"}
        try:
            with httpx.Client(timeout=self._timeout_s, headers=target.headers) as client:
                for _ in range(MAX_PAGES):
                    r = client.get(f"{target.base_url}/v1/models", params=params)
                    r.raise_for_status()
                    body: dict[str, Any] = r.json()
                    models += [
                        _option(m) for m in body.get("data") or [] if isinstance(m, dict) and m.get("id")
                    ]
                    if not body.get("has_more") or not body.get("last_id"):
                        break
                    params["after_id"] = str(body["last_id"])
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:300]
            raise ExternalError(
                "models_fetch_failed", f"{target.base_url}/v1/models: HTTP {e.response.status_code} {detail}"
            ) from e
        except (httpx.HTTPError, ValueError) as e:
            raise ExternalError("models_fetch_failed", f"{target.base_url}/v1/models: {e}") from e
        return list({m.id: m for m in models}.values())


def _option(raw: dict[str, Any]) -> ModelOption:
    model_id = str(raw["id"])
    return ModelOption(id=model_id, label=str(raw.get("display_name") or model_id))
