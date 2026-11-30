import shutil
from pathlib import Path

from limo.common.errors import ExternalError
from limo.executor.ports import Executor, ExecutorError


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
                raise _fail(path)
            branch = self._executor.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], path, self._timeout_s)
        except ExecutorError as e:
            raise _fail(path) from e
        if branch.code != 0 or not branch.stdout.strip():
            raise _fail(path)
        return branch.stdout.strip()

    def reachable(self, git_url: str, cwd: Path) -> tuple[bool, str]:
        """Whether git can list the remote's branches (it has at least one), and why not."""
        cwd.mkdir(parents=True, exist_ok=True)
        try:
            result = self._executor.run(["git", "ls-remote", "--heads", "--", git_url], cwd, self._timeout_s)
        except ExecutorError:
            return False, "git could not reach the repo"
        if result.code != 0:
            return False, "git could not reach the repo"
        if not result.stdout.strip():
            return False, "the repo has no commits yet; push one first"
        return True, "git reaches the repo"


def _fail(path: Path) -> ExternalError:
    shutil.rmtree(path, ignore_errors=True)
    return ExternalError("clone_failed", "could not clone the repository")
