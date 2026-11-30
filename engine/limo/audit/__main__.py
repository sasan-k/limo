"""Print the context report of a run, or of every audited run of a ticket.

usage: python -m limo.audit <run_id | TKT-n> [--project NAME] [--top N]
"""

import argparse
import sqlite3
import sys

from limo.audit.analysis import ContextReport, analyse_file
from limo.config import Settings


def _k(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)  # noqa: PLR2004


def _run_ids(settings: Settings, target: str, project: str | None) -> list[str]:
    if not target.startswith("TKT-"):
        return [target]
    sql = "SELECT r.id FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.ticket = ?"
    args: list[str] = [target]
    if project:
        sql += " AND p.name = ?"
        args.append(project)
    with sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True) as db:
        return [row[0] for row in db.execute(sql + " ORDER BY r.created_at", args)]


def _print(report: ContextReport) -> None:
    print(f"run {report.run_id}: sent {_k(report.sent_tokens)} tokens, output {_k(report.output_tokens)}")
    for s in report.sessions:
        curve = " ".join(_k(t.context_tokens) for t in s.turns)
        print(
            f"  session {s.session} ({s.agent}, {s.model}): {len(s.turns)} turns; fixed part"
            f" {_k(s.first_context_tokens)} tokens (skill {_k(s.system_prompt_chars)} chars,"
            f" tool specs {_k(s.tools_chars)} chars, task {_k(s.task_chars)} chars)"
        )
        print(f"    context per turn: {curve}")
    print("  by tool (calls, result chars, ≈tokens re-sent):")
    for t in report.by_tool:
        print(f"    {t.tool:<14} {t.calls:>4}  {_k(t.chars):>8}  {_k(t.resent_tokens):>8}")
    print("  biggest reads by ≈tokens re-sent (session/turn, chars × later turns):")
    for r in report.top_reads:
        print(
            f"    {_k(r.resent_tokens):>8}  s{r.session}/t{r.turn}  {r.tool} {r.target[:70]}"
            f"  ({_k(r.chars)} chars × {r.resent_turns})"
        )
    if report.repeats:
        print("  read more than once:")
        for p in report.repeats:
            print(f"    {p.count}×  {p.tool} {p.target[:70]}  ({_k(p.chars)} chars in all)")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m limo.audit", description=__doc__)
    parser.add_argument("target", help="a run id, or TKT-n for every audited run of that ticket")
    parser.add_argument("--project", help="project name, when ticket ids repeat across projects")
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()
    settings = Settings()
    found = 0
    for run_id in _run_ids(settings, args.target, args.project):
        path = settings.transcripts_dir / f"{run_id}.jsonl"
        if path.is_file():
            found += 1
            _print(analyse_file(path, args.top))
    if not found:
        print(f"no context-audit transcript for {args.target} (is the audit on? see /api/context-audit)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
