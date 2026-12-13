"""A CI job log cut to what a fix pass needs."""

import re
from typing import Any

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07]*\x07")
_SECTION = re.compile(r"^section_(start|end):\d+:\S+\r?", re.M)


def log_tail(log: str, lines: int = 60, chars: int = 4000) -> str:
    """The last lines of a CI job log, without colours or GitLab's section markers."""
    clean = _SECTION.sub("", _ANSI.sub("", log)).replace("\r\n", "\n")
    tail = "\n".join(line.rstrip() for line in clean.splitlines()[-lines:] if line.strip())
    return tail[-chars:]


# A line that reports a failure in the common runners' words (pytest, jest/vitest, go, rspec/cucumber,
# junit, behave, mocha …): its block is kept whatever its place in the log
_FAILURE = re.compile(
    r"\b(FAIL(ED|URE|URES)?|ERROR|Errors?:|AssertionError|assert(ion)? failed"
    r"|expected\b.*\b(got|but|to)\b|Traceback|panic:|Exception\b|failing"
    r"|[1-9]\d* (failures?|failed|errors?)\b)|✗|✘|×",
)
_CONTEXT_BEFORE, _CONTEXT_AFTER = 2, 8


def _clean(log: str) -> list[str]:
    return _SECTION.sub("", _ANSI.sub("", log)).replace("\r\n", "\n").splitlines()


def failure_blocks(log: str, chars: int = 5000) -> str:
    """Every block of the log that reports a failure (the line with a little before and after), merged and
    in order, cut at `chars`: a suite with several failures keeps them all, not only the last one's tail."""
    lines = [line.rstrip() for line in _clean(log)]
    keep: set[int] = set()
    for i, line in enumerate(lines):
        if _FAILURE.search(line):
            keep.update(range(max(0, i - _CONTEXT_BEFORE), min(len(lines), i + _CONTEXT_AFTER + 1)))
    out: list[str] = []
    last = -2
    for i in sorted(keep):
        if not lines[i].strip():
            continue
        if i > last + 1 and out:
            out.append("…")
        out.append(lines[i])
        last = i
    text = "\n".join(out)
    return text if len(text) <= chars else text[:chars].rstrip() + "\n… (cut)"


def job_report(log: str) -> str:
    """What a fix pass reads of a failed job's log: every failure block, then the last lines."""
    blocks = failure_blocks(log)
    tail = log_tail(log, lines=40, chars=2500)
    head = f"Failure lines from its log:\n```\n{blocks}\n```\n" if blocks else ""
    return f"{head}Last lines of its log:\n```\n{tail}\n```"


def failed_cases(report: dict[str, Any], suite: str, limit: int = 20, chars: int = 5000) -> str:
    """The failed and errored test cases of one suite of a GitLab pipeline test report (parsed JUnit XML):
    name, class, file and the start of its error; '' when the suite has none or is not in the report."""
    found = [s for s in report.get("test_suites") or [] if s.get("name") == suite]
    cases = [c for s in found for c in s.get("test_cases") or [] if c.get("status") in ("failed", "error")]
    lines: list[str] = []
    for c in cases[:limit]:
        where = " · ".join(str(x) for x in (c.get("classname"), c.get("file")) if x)
        error = " ".join(str(c.get("system_output") or c.get("stack_trace") or "").split())[:600]
        lines.append(
            f"- {c.get('name')}" + (f" ({where})" if where else "") + (f": {error}" if error else "")
        )
    if len(cases) > limit:
        lines.append(f"- … and {len(cases) - limit} more")
    text = "\n".join(lines)
    if not text:
        return ""
    cut = text if len(text) <= chars else text[:chars].rstrip() + "\n… (cut)"
    return f"Failed tests ({len(cases)}, from the pipeline's test report):\n{cut}\n"
