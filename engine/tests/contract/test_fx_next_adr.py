"""fx next-adr: ADR numbers are reserved, so tickets planned before one another merges never share one."""

import os
import subprocess
from pathlib import Path

FX = Path(__file__).resolve().parents[3] / "scripts" / "fx.py"


def _next(root: Path, ticket: str, repo: str | None = None) -> str:
    repo_args = ["--repo", repo] if repo else []
    argv = ["python3", str(FX), "next-adr", "work", "context/adr", ticket, *repo_args]
    env = {**os.environ, "FX_DB": str(root / "state.db"), "FX_SCOPE": "authz"}
    done = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_two_tickets_planned_before_either_merges_get_different_numbers(tmp_path: Path) -> None:
    """TKT-2 and TKT-6 both read ADR-7 as main's highest and both wrote ADR-8; with reservations they get
    ADR-9 and ADR-10 (ADR-8 is pending in work/adr/), and each repo counts on its own."""
    (tmp_path / "context/adr").mkdir(parents=True)
    (tmp_path / "context/adr/ADR-7.md").write_text("# ADR-7\n")
    (tmp_path / "work/adr/authz").mkdir(parents=True)
    (tmp_path / "work/adr/authz/ADR-8.md").write_text("# ADR-8\nsource: TKT-2\n")
    assert _next(tmp_path, "TKT-2", "authz") == "ADR-9"
    assert _next(tmp_path, "TKT-6", "authz") == "ADR-10"
    assert _next(tmp_path, "TKT-6", "authz-fe") == "ADR-8"
    assert _next(tmp_path, "TKT-6") == "ADR-8"
