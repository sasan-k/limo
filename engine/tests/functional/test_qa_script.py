"""scripts/qa.py, the tool QA collects its evidence with."""

import json
import os
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from limo.checks.evidence import stop_servers
from limo.config import Settings

SCRIPTS = Settings(_env_file=None).scripts_dir


def _qa(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "QA_DIR": str(folder)}
    return subprocess.run([str(SCRIPTS / "qa"), *args], env=env, capture_output=True, text=True, timeout=30)


@pytest.fixture
def port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _open(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture
def app(tmp_path: Path, port: int) -> Iterator[tuple[Path, int]]:
    (tmp_path / "index.html").write_text("hello")
    serve = ["python3", "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", str(tmp_path)]
    done = _qa(tmp_path / "qa", "serve", "app", "--url", f"http://127.0.0.1:{port}/", "--", *serve)
    assert done.returncode == 0, done.stderr
    yield tmp_path / "qa", port
    stop_servers(SCRIPTS, tmp_path / "qa")


def test_a_kept_call_has_the_real_response_and_no_credentials(app: tuple[Path, int]) -> None:
    folder, port = app
    url = f"http://127.0.0.1:{port}/index.html?api_key=s3cret&x=1"
    done = _qa(folder, "http", "get", "-H", "Authorization: Bearer s3cret", "-u", "me:s3cret", url)
    assert done.returncode == 0
    kept = (folder / "get.json").read_text()
    assert "s3cret" not in kept
    assert (json.loads(kept)["status"], json.loads(kept)["body"]) == (200, "hello")
    assert _qa(folder, "http", "get", url).returncode == 1  # evidence is never overwritten


def test_an_app_left_running_is_stopped_and_a_taken_port_is_refused(app: tuple[Path, int]) -> None:
    folder, port = app
    again = _qa(folder, "serve", "b", "--url", f"http://127.0.0.1:{port}/", "--", "sleep", "9")
    assert again.returncode == 1 and "use another port" in again.stderr
    assert _open(port)
    assert stop_servers(SCRIPTS, folder) == ["app"]
    assert not _open(port)


def test_an_app_that_does_not_start_says_why(tmp_path: Path, port: int) -> None:
    crash = ["python3", "-c", "raise SystemExit('no database')"]
    done = _qa(tmp_path, "serve", "app", "--url", f"http://127.0.0.1:{port}/", "--", *crash)
    assert done.returncode == 1 and "no database" in done.stderr


@pytest.mark.parametrize(
    ("result", "check", "problem"),
    [
        ("passed", {"result": "failed"}, "no failed one"),
        ("passed", {"evidence": []}, "no evidence"),
        ("passed", {"evidence": ["../x.json"]}, "no evidence file"),
        ("failed", {}, "needs a failed check"),
        ("great", {}, "result must be one of"),
    ],
)
def test_a_verdict_is_checked(tmp_path: Path, result: str, check: dict[str, object], problem: str) -> None:
    assert _qa(tmp_path, "run", "ok", "--", "true").returncode == 0
    full = {"title": "t", "note": "n", "result": "passed", "evidence": ["ok.json"], **check}
    verdict = {"result": result, "summary": "s", "checks": [full]}
    (tmp_path / "result.json").write_text(json.dumps(verdict))
    done = _qa(tmp_path, "check")
    assert done.returncode == 1 and problem in done.stderr
