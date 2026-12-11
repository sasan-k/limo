"""Commands in Limo's clones: a repo's own mise config is trusted; Limo's fx never goes through it."""

import os
from pathlib import Path

from limo.executor.local import LocalExecutor

UNTRUSTED = "are not trusted"


def test_a_repo_mise_config_under_limo_data_is_trusted(tmp_path: Path) -> None:
    repo = tmp_path / "data" / "workspaces" / "authz"
    repo.mkdir(parents=True)
    (repo / ".mise.toml").write_text('[env]\nLIMO_TEST_FOO = "bar"\n')
    argv = ["sh", "-c", "echo $LIMO_TEST_FOO"]

    trusted = LocalExecutor(trusted=tmp_path / "data").run(argv, repo, 30.0)

    assert (trusted.code, trusted.stdout.strip()) == (0, "bar"), trusted.stderr
    assert UNTRUSTED in LocalExecutor().run(argv, repo, 30.0).stderr


def test_fx_runs_without_the_repo_toolchain(tmp_path: Path) -> None:
    """A broken .mise.toml in the repo does not stop Limo's own script."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    fx = scripts / "fx"
    fx.write_text("#!/bin/sh\necho fx-ok\n")
    fx.chmod(0o755)
    (tmp_path / ".mise.toml").write_text("not toml [[[\n")

    result = LocalExecutor(path_prefix=scripts).run(["fx", "status"], tmp_path, 30.0)

    assert (result.code, result.stdout.strip()) == (0, "fx-ok"), result.stderr


def test_commands_get_the_engine_environment_but_not_its_credentials(tmp_path: Path, monkeypatch) -> None:
    """Proxies, CA certificates and tool config reach commands (installs work as in the user's shell); Limo's
    tokens and settings do not."""
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("LIMO_DATA_DIR", "/x")
    argv = ["sh", "-c", 'echo "$HTTPS_PROXY|${GITHUB_TOKEN:-none}|${LIMO_DATA_DIR:-none}"']

    result = LocalExecutor().run(argv, tmp_path, 30.0)

    assert result.stdout.strip() == "http://proxy.example:3128|none|none", result.stderr


def test_commands_run_in_their_own_session_without_the_engines_terminal(tmp_path: Path) -> None:
    """A command touching the terminal (a prompt, `docker -it`, raw mode) from the engine's process group got
    SIGTTOU, which stopped the engine too: every request hung. Its own session has no terminal to touch."""
    result = LocalExecutor().run(["sh", "-c", "ps -o sid= -p $$; cat"], tmp_path, 30.0)

    assert (result.code, result.stdout.split()) == (0, [result.stdout.split()[0]]), result.stderr
    assert int(result.stdout.split()[0]) != os.getsid(0)  # a new session; `cat` read nothing: stdin is closed
