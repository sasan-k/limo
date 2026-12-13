"""Every review ask Limo posts asks for approval in words a reviewer bot's filter reads as a yes: no negating
word in the 80 characters before any "approve" (Proxima read "a scenario not met); approve otherwise" as
"do not approve", and TKT-46 sat green with no approval)."""

import re

from limo.runner.shipping import _ask, _ask_after_catch_up, _ask_again

NEGATIONS = re.compile(
    r"\b(not|no|never|don'?t|doesn'?t|won'?t|cannot|can'?t|avoid|without|nothing|none)\b", re.I
)


def _approve_reads_as_yes(text: str) -> bool:
    spots = [m.start() for m in re.finditer(r"\bapprove\b", text, re.I)]
    return bool(spots) and all(not NEGATIONS.search(text[max(0, i - 80) : i]) for i in spots)


def test_every_ask_reads_as_a_request_to_approve() -> None:
    answers = (
        "✅ 1. reserved slug → fixed · proof: tests pass\n"
        "❓ 2. do not approve until X? → not done, please approve when happy"
    )
    for text in (
        _ask(["proxima"], "TKT-46"),
        _ask_after_catch_up(["proxima"]),
        _ask_again(["proxima"], ""),
        _ask_again(["proxima"], answers),
        _ask_again(["proxima"], answers, changed=False),
        _ask_again([], answers),
    ):
        assert _approve_reads_as_yes(text), text


def test_the_answers_are_still_quoted_whole_but_for_the_word() -> None:
    text = _ask_again(["ann"], "❓ 2. do not approve until X? → open a follow-up ticket")
    assert "do not sign off until X? → open a follow-up ticket" in text
    assert text.rstrip().endswith("please review and approve.")
