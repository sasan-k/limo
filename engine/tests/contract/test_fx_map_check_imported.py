"""fx map-check: an imported issue is one ticket; more than six scenarios in a ticket only warns."""

import os
import subprocess
from pathlib import Path

FX = Path(__file__).resolve().parents[3] / "scripts" / "fx.py"
REQUEST = "---\nid: RQ-1\nsource: https://host.example/issues/7\nsource_issue: 7\n---\n# Posts\n"


def _rq(root: Path, tickets: list[list[int]], imported: bool = True) -> subprocess.CompletedProcess[str]:
    folder = root / "work/requirements/RQ-1"
    (folder / "scenarios").mkdir(parents=True)
    (folder / "request.md").write_text(REQUEST if imported else "# Posts\n")
    count = sum(len(t) for t in tickets)
    feature = "Feature: Posts\n" + "".join(
        f"\n  @SC-{n} @REQ-1\n  Scenario: case {n}\n    Given a post\n    When read\n    Then shown\n"
        for n in range(1, count + 1)
    )
    (folder / "scenarios/posts.feature").write_text(feature)
    lines = ["requirement: RQ-1", "tickets:"]
    for i, scs in enumerate(tickets, 1):
        lines += [f"  - id: TKT-{i}", f"    title: Part {i}", "    scope: [api]"]
        lines += [f"    scenarios: [{', '.join(f'SC-{n}' for n in scs)}]", "    depends_on: []"]
    (folder / "map.yaml").write_text("\n".join(lines) + "\n")
    env = {**os.environ, "FX_DB": str(root / "state.db"), "FX_SCOPE": "shop"}
    argv = ["python3", str(FX), "map-check", "work"]
    return subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True)


def test_an_imported_issue_is_one_ticket_even_past_six_scenarios(tmp_path: Path) -> None:
    done = _rq(tmp_path, [list(range(1, 9))])
    assert done.returncode == 0
    assert "WARN" not in done.stdout


def test_an_imported_issue_split_into_two_tickets_fails(tmp_path: Path) -> None:
    done = _rq(tmp_path, [[1], [2]])
    assert done.returncode != 0
    assert "RQ-1: imported from an issue, so one ticket, not 2 (TKT-1, TKT-2)" in done.stdout + done.stderr


def test_a_written_request_past_six_scenarios_only_warns(tmp_path: Path) -> None:
    done = _rq(tmp_path, [list(range(1, 9))], imported=False)
    assert done.returncode == 0
    assert "WARN TKT-1: 8 scenarios > 6" in done.stdout
    assert "OK map" in done.stdout
