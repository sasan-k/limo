import re
import shutil
from pathlib import Path

from limo.common.errors import ExternalError
from limo.executor.ports import Executor, ExecutorError

CREDENTIALS = re.compile(r"://[^/@\s]+@")
GIT_HINT = "Please make sure you have the correct access rights"
PROGRESS = (
    "Cloning into",
    "remote: Counting",
    "remote: Compressing",
    "remote: Enumerating",
    "Receiving",
    "Resolving",
)


class Cloner:
    """Clones a repo into a workspace dir and tells its default branch; checks a URL without cloning."""

    def __init__(self, executor: Executor, timeout_s: float) -> None:
        self._executor = executor
        self._timeout_s = timeout_s

    def clone(self, git_url: str, path: Path) -> str:
        """Clone `git_url` to `path` and return the checked-out branch; nothing is left behind on failure."""
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = self._executor.run(
                ["git", "clone", "--", git_url, str(path)], path.parent, self._timeout_s
            )
            if result.code != 0:
                raise _fail(path, git_reason(result.stderr))
            branch = self._executor.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], path, self._timeout_s)
        except ExecutorError as e:
            raise _fail(path, git_reason(str(e))) from e
        if branch.code != 0 or not branch.stdout.strip():
            raise _fail(path, f"cloned, but its branch could not be read: {git_reason(branch.stderr)}")
        return branch.stdout.strip()

    def reachable(self, git_url: str, cwd: Path) -> tuple[bool, str]:
        """Whether git can list the remote's branches (it has at least one), and why not."""
        cwd.mkdir(parents=True, exist_ok=True)
        try:
            result = self._executor.run(["git", "ls-remote", "--heads", "--", git_url], cwd, self._timeout_s)
        except ExecutorError as e:
            return False, f"git could not reach the repo: {git_reason(str(e))}"
        if result.code != 0:
            return False, f"git could not reach the repo: {git_reason(result.stderr)}"
        if not result.stdout.strip():
            return False, "the repo has no commits yet; push one first"
        return True, "git reaches the repo"


def git_reason(output: str) -> str:
    """Why a clone or ls-remote failed: git's error lines (up to its "Please make sure ..." hint, without
    progress lines), without any user:password in a URL."""
    lines = [line.strip() for line in output.split(GIT_HINT)[0].splitlines()]
    reason = " · ".join(line for line in lines if line and not line.startswith(PROGRESS))[-300:]
    return CREDENTIALS.sub("://", reason) or "no output"


def _fail(path: Path, reason: str) -> ExternalError:
    shutil.rmtree(path, ignore_errors=True)
    return ExternalError("clone_failed", f"could not clone the repository: {reason}")
