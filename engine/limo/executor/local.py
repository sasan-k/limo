import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from limo.executor.ports import CommandResult, ExecutorError

OUTPUT_LIMIT = 20_000  # what a test or tool run keeps of its output (it is shown to agents and in the UI)
# Run directly, not through `mise exec`: they need no project toolchain, and mise inside a target repo would
# read that repo's mise.toml / .tool-versions (install its tools, or fail on an untrusted config).
# fx is Limo's own stdlib script: the target repo's toolchain has nothing to do with it.
DIRECT = frozenset({"git", "glab", "fx"})
PARSED = frozenset({"git", "glab"})  # output Limo parses (JSON, file lists): never cut
# Kept from commands: Limo's own credentials and settings, and the engine's own virtualenv. Everything else of
# the engine's environment (proxies, CA certificates, locale, mise/npm/pip config) reaches every command, so a
# tool install or upgrade works as it does in the user's shell.
KEPT_OUT = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "GITLAB_TOKEN",
        "GLAB_TOKEN",
        "VIRTUAL_ENV",
    }
)


def command_env() -> dict[str, str]:
    """The engine's environment without what `KEPT_OUT` and `LIMO_*` name."""
    return {k: v for k, v in os.environ.items() if k not in KEPT_OUT and not k.startswith("LIMO_")}


class LocalExecutor:
    def __init__(self, path_prefix: Path | None = None, trusted: Path | None = None) -> None:
        self._path_prefix = path_prefix
        # Limo's clones and worktrees: their mise config is trusted (the user added these repos to build and
        # test them), else mise refuses every command in a repo that has a .mise.toml.
        self._trusted = trusted

    def run(
        self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
    ) -> CommandResult:
        path = os.environ.get("PATH", "")
        if self._path_prefix is not None:
            path = f"{self._path_prefix}{os.pathsep}{path}"
        base = {**command_env(), "PATH": path, "HOME": os.environ.get("HOME", ""), "GIT_TERMINAL_PROMPT": "0"}
        if self._trusted is not None:
            base["MISE_TRUSTED_CONFIG_PATHS"] = str(self._trusted)
        try:
            proc = subprocess.run(
                list(argv) if argv[0] in DIRECT else ["mise", "exec", "--", *argv],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                # Its own session, without the engine's terminal: a command that touches the terminal (a
                # prompt, `docker -it`, a tool setting raw mode) got SIGTTOU/SIGTTIN, which stops the whole
                # process group, the engine included: every request then hung.
                start_new_session=True,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env={**base, **(env or {})},
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as e:
            raise ExecutorError(str(e)) from e
        if argv[0] in PARSED:  # parsed by Limo (JSON, file lists): cut, it would be wrong, not shorter
            return CommandResult(code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr[:OUTPUT_LIMIT])
        return CommandResult(
            code=proc.returncode,
            stdout=proc.stdout[:OUTPUT_LIMIT],
            stderr=proc.stderr[:OUTPUT_LIMIT],
        )
