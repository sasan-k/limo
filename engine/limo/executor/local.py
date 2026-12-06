import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from limo.executor.ports import CommandResult, ExecutorError

OUTPUT_LIMIT = 20_000  # what a test or tool run keeps of its output (it is shown to agents and in the UI)
# Run directly, not through `mise exec`: they need no project toolchain, and mise inside a target repo would
# read that repo's mise.toml / .tool-versions (install its tools, or fail on an untrusted config).
DIRECT = frozenset({"git", "glab"})


class LocalExecutor:
    def __init__(self, path_prefix: Path | None = None) -> None:
        self._path_prefix = path_prefix

    def run(
        self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
    ) -> CommandResult:
        path = os.environ.get("PATH", "")
        if self._path_prefix is not None:
            path = f"{self._path_prefix}{os.pathsep}{path}"
        base = {"PATH": path, "HOME": os.environ.get("HOME", "")}
        try:
            proc = subprocess.run(
                list(argv) if argv[0] in DIRECT else ["mise", "exec", "--", *argv],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env={**base, **(env or {})},
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as e:
            raise ExecutorError(str(e)) from e
        if argv[0] in DIRECT:  # parsed by Limo (JSON, file lists): cut, it would be wrong, not shorter
            return CommandResult(code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr[:OUTPUT_LIMIT])
        return CommandResult(
            code=proc.returncode,
            stdout=proc.stdout[:OUTPUT_LIMIT],
            stderr=proc.stderr[:OUTPUT_LIMIT],
        )
