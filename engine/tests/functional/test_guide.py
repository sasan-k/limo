"""The production check guide: once every ticket of a requirement is done, the runner starts one guide run
that writes check.md, a plain-language checklist; Write guide runs it again; its items can be ticked."""

from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run, write_workspace_file
from tests.fakes.llm import FakeLlm, final
from tests.functional.test_requirements import REQS, _create, _spec, _ticket_outputs, _write

STEP = "/api/projects/shop/step"
GUIDE = "work/requirements/RQ-2/check.md"
CHECKS = (
    "# How to check RQ-2 in production\n\nThe cart now shows tax.\n\n## Checks\n"
    "- [ ] Open the cart → add 2 apples → the tax line shows $0.60\n"
    "- [ ] Empty the cart → no tax line\n"
)


def _cart_done(settings: Settings) -> None:
    """RQ-1's tickets finished, so the runner has no ticket of its own to move."""
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")


def _done_requirement(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    _cart_done(settings)
    _create(client)
    llm.script = _ticket_outputs()
    _spec(client)
    report = "## Files changed\n- cart.py\n"
    write_workspace_file(settings, "shop", "work/reports/TKT-4-build-r0-1.md", report)
    set_status(settings, "shop", "TKT-4", "done")


def test_the_runner_writes_the_guide_once_every_ticket_is_done(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _done_requirement(client, llm, settings, tmp_path)
    llm.script = [_write(GUIDE, CHECKS), final()]
    r = client.post(STEP).json()
    assert (r["reason"], r["run"]["agent"], r["run"]["requirement"]) == ("started", "guide", "RQ-2")
    wait_run(client, r["run"]["id"])
    task = llm.requests[-2].messages[0]["content"]
    assert task.startswith("requirement=RQ-2")
    for path in ("request.md", "reqs.md", "map.yaml", "scenarios/tax.feature"):
        assert f'<file path="work/requirements/RQ-2/{path}">' in task
    assert '<file path="work/reports/TKT-4-build-r0-1.md">' in task
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["guide"]["status"] == "succeeded"
    assert next(f for f in detail["files"] if f["path"] == "check.md")["content"] == CHECKS
    assert client.post(STEP).json() == {"run": None, "reason": "no_ready_ticket"}  # once


def test_the_guide_writes_only_its_check_file(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _done_requirement(client, llm, settings, tmp_path)
    reqs = settings.workspaces_dir / "shop" / "work/requirements/RQ-2/reqs.md"
    before = reqs.read_text()
    llm.script = [_write("work/requirements/RQ-2/reqs.md", "changed"), final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert reqs.read_text() == before  # the write was refused by the guide's scope


def test_no_guide_while_a_ticket_is_open_or_when_every_ticket_was_abandoned(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    _cart_done(settings)
    _create(client)
    llm.script = _ticket_outputs()
    _spec(client)
    assert client.post(STEP).json()["run"] is None
    set_status(settings, "shop", "TKT-4", "abandoned")
    assert client.get(f"{REQS}/RQ-2").json()["status"] == "done"
    assert client.post(STEP).json() == {"run": None, "reason": "no_ready_ticket"}


def test_write_guide_runs_again_only_on_a_done_requirement(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    _cart_done(settings)
    _create(client)
    r = client.post(f"{REQS}/RQ-2/guide")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "requirement_not_done")
    llm.script = _ticket_outputs()
    _spec(client)
    set_status(settings, "shop", "TKT-4", "done")
    llm.script = [_write(GUIDE, CHECKS), final()]
    r = client.post(f"{REQS}/RQ-2/guide")
    assert r.status_code == 202, r.text
    assert wait_run(client, r.json()["id"])["status"] == "succeeded"
    assert client.post(STEP).json()["run"] is None  # written: the runner does not write it again


def test_guide_items_are_ticked_in_the_file(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _done_requirement(client, llm, settings, tmp_path)
    item = f"{REQS}/RQ-2/guide/items"
    assert client.put(f"{item}/0", json={"checked": True}).status_code == 404  # no guide yet
    write_workspace_file(settings, "shop", GUIDE, CHECKS)
    assert client.put(f"{item}/1", json={"checked": True}).status_code == 204
    text = (settings.workspaces_dir / "shop" / GUIDE).read_text()
    assert "- [ ] Open the cart" in text and "- [x] Empty the cart" in text
    assert client.put(f"{item}/1", json={"checked": False}).status_code == 204
    assert (settings.workspaces_dir / "shop" / GUIDE).read_text() == CHECKS
    r = client.put(f"{item}/2", json={"checked": True})
    assert (r.status_code, r.json()["error"]["code"]) == (404, "item_not_found")
