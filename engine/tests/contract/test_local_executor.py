"""Commands in Limo's clones: a repo's own mise config is trusted; Limo's fx never goes through it."""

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
