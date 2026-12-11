"""Fewer review rounds: a fix pass starts with the plan's Design, the build's changes and every earlier round
with its answers; status replies start no fix pass; changes outside the plan show in the MR description."""

import json
from pathlib import Path

import pytest

from limo.agents.review_context import LEDGER_CHARS, ledger, review_preloads
from limo.runner.mr_text import mr_description
from limo.runner.shipping import no_action

PLAN = "---\nrevision: 1\n---\n# TKT-1\n\n## Design\nA cart_total() helper.\n\n## Steps\n- STEP-1\n"
REPORT = (
    "# Build report TKT-1\n\n## Files changed\n- `src/cart.py` (edited)\n\n"
    "## Deviations\n- `mise.toml`: pinned node 22 — why: CI uses 22 — checked: node -v\n"
)


def _write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text)


def test_a_fix_pass_starts_with_the_design_the_build_s_changes_and_every_round(tmp_path: Path) -> None:
    _write(tmp_path, "work/plans/TKT-1.md", PLAN)
    _write(tmp_path, "work/reports/TKT-1-build-r1-1.md", REPORT)
    _write(tmp_path, "work/reports/TKT-1-review-1.md", "- @ann: rename total()\n")
    _write(tmp_path, "work/reports/TKT-1-build-review-1.md", "✅ 1. rename → cart_total() · proof: grep\n")
    _write(tmp_path, "work/reports/TKT-1-review-2.md", "- @ann: and log it\n")

    loaded = {p.path: p.text for p in review_preloads(tmp_path, "TKT-1")}

    assert loaded["work/plans/TKT-1.md (## Design only)"] == "A cart_total() helper."
    assert "`mise.toml`: pinned node 22" in loaded["latest build report (Files changed, Deviations)"]
    rounds = loaded["review ledger (every round: comments and your answers)"]
    assert rounds.index("### Round 1") < rounds.index("✅ 1. rename") < rounds.index("### Round 2")
    assert rounds.endswith("(not answered yet: this pass answers it)")


def test_the_ledger_keeps_the_newest_rounds_when_long(tmp_path: Path) -> None:
    for k in range(1, 6):
        _write(tmp_path, f"work/reports/TKT-1-review-{k}.md", f"- @ann: round {k} " + "x" * 5000 + "\n")
    text = ledger(tmp_path, "TKT-1")
    assert len(text) <= LEDGER_CHARS + 200
    assert "round 5" in text and "round 1 " not in text


@pytest.mark.parametrize(
    ("body", "skip"),
    [
        ("I'm still working on an earlier request on this one", True),
        ("LGTM", True),
        ("Looks good to me!", True),
        ("No issues found.", True),
        ("Rename total() to cart_total()", False),
        ("Looks good, but validate the quantity in `add()`", False),
        ("Approved, the review came back clean. Nit: rename total()", False),
    ],
)
def test_status_and_approval_replies_need_no_fix(body: str, skip: bool) -> None:
    assert no_action(body) is skip


def test_the_mr_description_shows_changes_outside_the_plan(tmp_path: Path) -> None:
    _write(tmp_path, "work/plans/TKT-1.md", PLAN)
    _write(tmp_path, "work/reports/TKT-1-build-r1-1.md", REPORT)
    board = json.dumps([{"id": "TKT-1", "title": "Cart total"}])
    text = mr_description(tmp_path, "TKT-1", board, {})
    assert "## Changes outside the plan\n- `mise.toml`: pinned node 22" in text
    _write(
        tmp_path,
        "work/reports/TKT-1-build-r1-1.md",
        REPORT.split("## Deviations")[0] + "## Deviations\n- none\n",
    )
    assert "Changes outside the plan" not in mr_description(tmp_path, "TKT-1", board, {})


def test_the_mr_description_shows_the_checks_the_agent_ran(tmp_path: Path) -> None:
    _write(tmp_path, "work/plans/TKT-1.md", PLAN)
    checks = (
        "## Pre-review gate\n- ✅ unit: go test ./... — passed\n- ⚠️ acceptance: not run — needs SpiceDB\n"
    )
    _write(tmp_path, "work/reports/TKT-1-build-r1-1.md", REPORT + "\n" + checks)
    text = mr_description(tmp_path, "TKT-1", json.dumps([{"id": "TKT-1", "title": "Cart total"}]), {})
    assert "## Checks run before review\n- ✅ unit: go test ./... — passed\n- ⚠️ acceptance: not run" in text
