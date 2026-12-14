"""Without the Verify stage a built ticket whose branch leaves a `context/` file its plan's Doc updates name
untouched does not ship yet: Close applies them (checked against the code), then its MR opens."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
DOCS = "\n## Doc updates\n- context/api.md: add GET /cart/total\n- context/glossary.md: none\n"


def _build(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path, files: dict[str, str]
) -> None:
    add_cart_project(client, tmp_path)
    plan = settings.workspaces_dir / "shop" / "work/plans/TKT-1.md"
    plan.write_text(plan.read_text() + DOCS)
    set_status(settings, "shop", "TKT-1", "planned")
    writes = [tool_use("write_file", {"path": p, "content": c}) for p, c in files.items()]
    llm.script = [
        *writes,
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}),
        final(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])


@NO_VERIFY
def test_a_build_that_left_its_doc_updates_goes_to_close_before_its_mr_opens(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build(client, llm, settings, tmp_path, {"src/cart.py": "def total() -> int:\n    return 1\n"})
    client.post(STEP)
    assert get_status(settings, "shop", "TKT-1") == "verified"
    assert not host.mrs
    llm.script = [
        tool_use("write_file", {"path": "context/api.md", "content": "# API\n- GET /cart/total\n"}),
        tool_use(
            "write_file", {"path": "work/reports/TKT-1-close.md", "content": "---\nticket: TKT-1\n---\n"}
        ),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=review"]}),
        final(),
    ]
    run = client.post(STEP).json()["run"]
    assert run["agent"] == "close"
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert host.mrs


@NO_VERIFY
def test_a_build_that_applied_its_doc_updates_ships_at_once(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    files = {
        "src/cart.py": "def total() -> int:\n    return 1\n",
        "context/api.md": "# API\n- GET /cart/total\n",
    }
    _build(client, llm, settings, tmp_path, files)
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert host.mrs
