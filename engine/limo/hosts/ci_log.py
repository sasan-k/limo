"""A CI job log cut to what a fix pass needs."""

import re

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07]*\x07")
_SECTION = re.compile(r"^section_(start|end):\d+:\S+\r?", re.M)


def log_tail(log: str, lines: int = 60, chars: int = 4000) -> str:
    """The last lines of a CI job log, without colours or GitLab's section markers."""
    clean = _SECTION.sub("", _ANSI.sub("", log)).replace("\r\n", "\n")
    tail = "\n".join(line.rstrip() for line in clean.splitlines()[-lines:] if line.strip())
    return tail[-chars:]
