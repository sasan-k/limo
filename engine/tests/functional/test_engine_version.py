import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from limo.version import VersionInfo


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, message: str) -> str:
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_ft_32_1_version_is_the_commit_at_start_and_turns_stale_after_a_pull(tmp_path: Path) -> None:
    """FT-32.1 the engine reports the checkout's commit at start; once the checkout moves on (a pull without
    a restart) it says stale and names the new commit; packed refs and a detached HEAD are read too."""
    _git(tmp_path, "init", "-q", "-b", "main")
    first = _commit(tmp_path, "one")
    info = VersionInfo(tmp_path)
    assert (info.get().commit, info.get().stale) == (first, False)
    second = _commit(tmp_path, "two")
    _git(tmp_path, "pack-refs", "--all")
    version = info.get()
    assert (version.commit, version.checkout, version.stale) == (first, second, True)
    _git(tmp_path, "checkout", "-q", "--detach", first)
    assert info.get().stale is False
    assert VersionInfo(tmp_path / "nowhere").get().commit is None


def test_ft_32_2_version_endpoint(client: TestClient) -> None:
    """FT-32.2 GET /api/version answers with the engine's commit and start time."""
    body = client.get("/api/version").json()
    assert set(body) == {"commit", "started_at", "checkout", "stale"}
    assert body["stale"] is False
