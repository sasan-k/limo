"""QA and Docs between Build and the push: the change is used and proof kept, the user guide follows, a person
approves the proof before the ticket's first MR, and fix passes are checked again without asking."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

SHOP = "/api/projects/shop"
STEP = f"{SHOP}/step"
PROOF = f"{SHOP}/tickets/TKT-1/proof"
GUIDE = {"README.md": "# Shop\nThe cart shows a total.\n", "context/INDEX.md": "# Index\n"}


def _flow(**extra: Any) -> pytest.MarkDecorator:
    on = {"verify_stage": False, "qa_stage": True, "docs_stage": True, **extra}
    return pytest.mark.parametrize("settings", [on], indirect=True)


def _write(path: str, content: str) -> Any:
    return tool_use("write_file", {"path": path, "content": content})


def _run(*argv: str) -> Any:
    return tool_use("run_command", {"argv": list(argv)})


def _build(total: int) -> list[Any]:
    code = f"def total() -> int:\n    return {total}\n"
    return [_write("src/cart.py", code), _run("fx", "set", "work", "TKT-1", "status=built"), final()]


def _qa(k: int, result: str = "passed", evidence: str = "total.json") -> list[Any]:
    seen = "skipped" if result == "blocked" else result
    check = {"title": "Total shows", "result": seen, "note": f"seen {result}", "evidence": [evidence]}
    verdict = {"result": result, "summary": f"The total {result}.", "checks": [check]}
    return [
        _run("qa", "run", "total", "--", "python3", "-c", "print('total 6')"),
        _write(f"work/qa/TKT-1/{k}/result.json", json.dumps(verdict)),
        _run("qa", "check"),
        final(),
    ]


def _docs(*edits: Any, result: str = "none") -> list[Any]:
    report = f"result: {result}\nThe README explains the total.\n"
    return [*edits, _write("work/reports/TKT-1-docs.md", report), final()]


def _start(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path, extra=GUIDE)
    set_status(settings, "shop", "TKT-1", "planned")
    for other in ("TKT-2", "TKT-3"):
        set_status(settings, "shop", other, "abandoned")


def _next(client: TestClient, llm: FakeLlm, script: list[Any]) -> dict[str, Any]:
    """Step until a run starts (a step may only move the ticket), let it play `script`; the finished run."""
    llm.script = script
    for _ in range(4):
        run = client.post(STEP).json()["run"]
        if run is not None:
            return wait_run(client, run["id"])
    raise AssertionError("no run started")


def _to_approval(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    _start(client, settings, tmp_path)
    assert _next(client, llm, _build(6))["agent"] == "build"
    assert _next(client, llm, _qa(1))["status"] == "succeeded"
    assert _next(client, llm, _docs(_write("README.md", "# Shop\nWith tax.\n"), result="updated"))
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"


def _origin(tmp_path: Path, rel: str) -> str:
    out = subprocess.run(
        ["git", "show", f"limo/TKT-1:{rel}"], cwd=tmp_path / "shop.git", capture_output=True, text=True
    )
    return out.stdout


@_flow()
def test_the_first_mr_waits_for_a_person_who_sees_the_proof_and_the_docs_summary(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _to_approval(client, llm, settings, tmp_path)
    client.post(STEP)
    assert host.mrs == {} and _origin(tmp_path, "src/cart.py") == ""  # nothing pushed either

    (item,) = client.get("/api/inbox").json()
    assert (item["kind"], item["stage"], item["ticket"]) == ("approval", "qa", "TKT-1")
    proof = client.get(PROOF).json()
    assert proof["qa"]["round"] == 1 and proof["qa"]["checks"][0]["evidence"] == ["total.json"]
    assert proof["docs"] == {
        "result": "updated",
        "summary": "The README explains the total.",
        "files": ["README.md"],
    }
    kept = client.get(f"{PROOF}/1/total.json").json()
    assert (kept["exit"], kept["output"]) == (0, "total 6\n")

    client.post(f"{SHOP}/tickets/TKT-1/approve")
    client.post(STEP)
    assert get_status(settings, "shop", "TKT-1") == "review" and len(host.mrs) == 1
    assert "With tax" in _origin(tmp_path, "README.md")  # the user guide ships in the same MR
    said = json.dumps([n.body for n in host.mrs[1].notes]) + host.mrs[1].description
    assert "total 6" not in said and "work/qa" not in said  # the proof stays in Limo
    assert client.get("/api/inbox").json() == []


@_flow()
def test_sent_back_goes_to_build_with_the_note_and_is_tried_again(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _to_approval(client, llm, settings, tmp_path)
    llm.script = _build(7)
    run = client.post(f"{SHOP}/tickets/TKT-1/reject", json={"note": "Show 7."}).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "qa=1") and "Show 7." in run["note"]
    wait_run(client, run["id"])
    assert _next(client, llm, _qa(2))["args"] == "round=2"
    _next(client, llm, _docs())
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval" and host.mrs == {}
    proof = client.get(PROOF).json()
    assert proof["qa"]["round"] == 2 and proof["docs"]["result"] == "none"


@_flow()
def test_qa_again_tries_the_same_change_without_a_build_and_keeps_the_docs(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    again = f"{SHOP}/tickets/TKT-1/rerun-qa"
    _start(client, settings, tmp_path)
    assert client.post(again).status_code == 409  # nothing to try yet
    _next(client, llm, _build(6))
    _next(client, llm, _qa(1, "blocked"))
    _next(client, llm, _docs(_write("README.md", "# Shop\nWith tax.\n"), result="updated"))
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"

    llm.script = _qa(2)
    run = client.post(again).json()["run"]
    assert (run["agent"], run["args"]) == ("qa", "round=2")
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval" and host.mrs == {}
    proof = client.get(PROOF).json()
    assert proof["qa"]["result"] == "passed" and proof["docs"]["files"] == ["README.md"]

    client.post(f"{SHOP}/tickets/TKT-1/approve")
    client.post(STEP)
    assert "With tax" in _origin(tmp_path, "README.md")


@_flow()
def test_failed_qa_goes_to_build_with_its_findings_and_twice_to_the_resolver(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _start(client, settings, tmp_path)
    _next(client, llm, _build(5))
    assert _next(client, llm, _qa(1, "failed"))["agent"] == "qa"
    assert get_status(settings, "shop", "TKT-1") == "planned"
    assert client.get("/api/inbox").json() == []  # nobody is asked
    fix = _next(client, llm, _build(5))
    assert fix["args"] == "qa=1" and "work/qa/TKT-1/1/total.json" in fix["note"]
    _next(client, llm, _qa(2, "failed"))
    assert get_status(settings, "shop", "TKT-1") == "blocked"
    retry = '```json\n{"type": "retry", "stage": "qa", "why": "wrong port"}\n```'
    assert _next(client, llm, [final(retry)])["agent"] == "resolver"
    assert _next(client, llm, _qa(3))["args"] == "round=3"
    assert get_status(settings, "shop", "TKT-1") == "docs" and host.mrs == {}


@_flow()
def test_review_fixes_are_checked_again_but_nobody_is_asked(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _to_approval(client, llm, settings, tmp_path)
    client.post(f"{SHOP}/tickets/TKT-1/approve")
    client.post(STEP)
    host.request_changes(1, "Return 8", "ann")
    client.post(f"{SHOP}/poll")
    assert _next(client, llm, _build(5))["args"] == "review=1"
    assert _next(client, llm, _qa(2, "failed"))["agent"] == "qa"
    client.post(f"{SHOP}/poll")  # the MR check must not push what QA refused
    assert "return 6" in _origin(tmp_path, "src/cart.py")
    assert _next(client, llm, _build(8))["args"] == "qa=2"
    _next(client, llm, _qa(3))
    client.post(f"{SHOP}/poll")
    assert "return 6" in _origin(tmp_path, "src/cart.py")
    _next(client, llm, _docs())
    client.post(STEP)
    assert "return 8" in _origin(tmp_path, "src/cart.py")
    assert get_status(settings, "shop", "TKT-1") == "review" and client.get("/api/inbox").json() == []


@_flow()
def test_docs_turned_off_in_settings_is_skipped_also_for_a_ticket_already_waiting_for_it(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    assert client.get("/api/docs-agent").json() == {"enabled": True}
    _start(client, settings, tmp_path)
    _next(client, llm, _build(6))
    _next(client, llm, _qa(1))
    assert get_status(settings, "shop", "TKT-1") == "docs"
    assert client.put("/api/docs-agent", json={"enabled": False}).json() == {"enabled": False}
    assert client.post(STEP).json()["run"] is None
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    assert client.get(PROOF).json()["docs"] is None


@_flow(qa_stage=False)
def test_with_qa_off_docs_still_runs_and_no_approval_is_asked(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _start(client, settings, tmp_path)
    _next(client, llm, _build(6))
    assert _next(client, llm, _docs())["agent"] == "docs"
    client.post(STEP)
    assert len(host.mrs) == 1


@_flow()
def test_a_verdict_without_evidence_does_not_count(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _start(client, settings, tmp_path)
    _next(client, llm, _build(6))
    run = _next(client, llm, _qa(1, evidence="cart.webm"))
    assert run["status"] == "failed" and "no evidence file cart.webm" in run["error"]
    assert get_status(settings, "shop", "TKT-1") == "qa"


@_flow()
def test_qa_and_docs_write_only_their_own_and_qa_leftovers_do_not_ship(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _start(client, settings, tmp_path)
    _next(client, llm, _build(6))
    left = _run("python3", "-c", "open('src/cart.py','w').write('x'); open('junk.db','w').write('x')")
    forged = _write("work/qa/TKT-1/1/fake.json", "{}")
    run = _next(client, llm, [_write("src/cart.py", "x"), forged, left, *_qa(1)])
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert [c["status"] for c in calls if c["name"] != "preload"][:3] == ["rejected", "rejected", "ok"]
    tree = settings.tickets_dir / "shop" / "TKT-1"
    assert "return 6" in (tree / "src/cart.py").read_text() and not (tree / "junk.db").exists()
    run = _next(client, llm, _docs(_write("src/cart.py", "x"), _write("context/INDEX.md", "x")))
    assert client.get(PROOF).json()["docs"]["files"] == []


@_flow()
def test_evidence_is_served_only_from_the_round(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _to_approval(client, llm, settings, tmp_path)
    assert client.get(PROOF, params={"round": 1}).json()["qa"]["round"] == 1
    assert client.get(PROOF, params={"round": 2}).json()["qa"] is None
    assert client.get(f"{PROOF}/2/total.json").status_code == 404
    assert client.get(f"{PROOF}/1/..%2f..%2fmap.yaml").status_code in (404, 422)
    assert client.get(f"{PROOF}/1/.servers.json").status_code == 422
