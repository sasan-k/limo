"""A feedback run's answer split into the MR reply, MR settings and the human's to-dos."""

from limo.artifacts.answer import describe, parse_answer
from limo.hosts.ports import MrChanges


def test_answer_without_sections_is_all_reply() -> None:
    parsed = parse_answer("- n1: fixed layout.md\n- n2: not changed — wrong path")
    assert parsed.reply == "- n1: fixed layout.md\n- n2: not changed — wrong path"
    assert (parsed.changes, parsed.needs_you) == (None, [])


def test_sections_leave_the_reply_and_other_headings_stay() -> None:
    parsed = parse_answer(
        "## Answers\n- n1: fixed\n\n## Needs you\n- Pick a Go version\n  for CI\n- none\n\n"
        "## MR changes\n- labels: `type::docs`, area::authz\n- assignee: @ann\n"
    )
    assert parsed.reply == "## Answers\n- n1: fixed"
    assert parsed.needs_you == ["Pick a Go version for CI"]
    assert parsed.changes == MrChanges(labels=("type::docs", "area::authz"), assignee="@ann")
    assert describe(parsed.changes) == "labels type::docs, area::authz; assignee @ann"
