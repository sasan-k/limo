import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from limo.executor.ports import CommandResult, Executor, ExecutorError

# Used only where git has no identity configured: commits are otherwise authored by the configured user, as a
# terminal push would be (hosts may reject authors who are not project members, e.g. GitLab's push rules).
FALLBACK_IDENTITY = ("-c", "user.name=Agent", "-c", "user.email=agent@localhost")


class GitError(Exception):
    pass


@dataclass(frozen=True)
class CommitAuthor:
    name: str
    email: str
    scope: Literal["repo", "user", "none"]  # repo: own git config; user: global or system; none: unset


@dataclass(frozen=True)
class Publication:
    """Files to put on a review branch: `files` (repo path → file with its new content); files under
    `folder` that `files` lacks are deleted from the branch."""

    branch: str
    base: str
    files: Mapping[str, Path]
    folder: str
    message: str


@dataclass(frozen=True)
class FileVersion:
    version: str
    saved_at: str
    message: str


class GitOps:
    def __init__(self, executor: Executor, timeout_s: float) -> None:
        self._executor = executor
        self._timeout_s = timeout_s

    def _git(self, workspace: Path, *args: str, env: Mapping[str, str] | None = None) -> CommandResult:
        try:
            return self._executor.run(["git", *args], workspace, self._timeout_s, env=env)
        except ExecutorError as e:
            raise GitError(str(e)) from e

    def _identity(self, workspace: Path) -> tuple[str, ...]:
        """No overrides when git already knows who commits here (repo, global or env config)."""
        return () if self.commit_author(workspace).scope != "none" else FALLBACK_IDENTITY

    def commit_author(self, workspace: Path) -> CommitAuthor:
        """Who commits in this clone (and its ticket worktrees), and where git found it."""
        local = [self._config(workspace, "--local", key) for key in ("user.name", "user.email")]
        if all(local):
            return CommitAuthor(local[0], local[1], "repo")
        name, email = (self._config(workspace, key) for key in ("user.name", "user.email"))
        return CommitAuthor(name, email, "user" if name and email else "none")

    def set_commit_author(self, workspace: Path, name: str, email: str) -> None:
        """Save the clone's own author; empty name and email drop it (the user's git config applies)."""
        for key, value in (("user.name", name), ("user.email", email)):
            args = ("config", "--local", key, value) if value else ("config", "--local", "--unset-all", key)
            result = self._git(workspace, *args)
            if result.code not in (0, 5):  # 5: --unset of a key that is not set
                raise GitError(result.stderr)

    def _config(self, workspace: Path, *args: str) -> str:
        return self._git(workspace, "config", *args).stdout.strip()

    def _has_ref(self, workspace: Path, ref: str) -> bool:
        return self._git(workspace, "rev-parse", "--verify", "--quiet", ref).code == 0

    def start_ticket(self, workspace: Path, branch: str, base: str) -> None:
        fetched = self._git(workspace, "fetch", "origin")
        if fetched.code != 0:
            raise GitError(fetched.stderr)
        if self._has_ref(workspace, f"refs/heads/{branch}"):
            checkout = self._git(workspace, "checkout", branch)
        elif self._has_ref(workspace, f"refs/remotes/origin/{branch}"):
            checkout = self._git(workspace, "checkout", "-B", branch, f"origin/{branch}")
        else:
            checkout = self._git(workspace, "checkout", "-B", branch, f"origin/{base}")
        if checkout.code != 0:
            raise GitError(checkout.stderr)

    def add_worktree(self, repo: Path, path: Path, branch: str, base: str) -> None:
        """Check out `branch` in a new worktree at `path`: the local branch, else origin's, else a new
        branch from origin's `base`."""
        self.fetch(repo)
        if self._has_ref(repo, f"refs/heads/{branch}"):
            args: tuple[str, ...] = ("worktree", "add", str(path), branch)
        elif self._has_ref(repo, f"refs/remotes/origin/{branch}"):
            args = ("worktree", "add", "-b", branch, str(path), f"origin/{branch}")
        else:
            args = ("worktree", "add", "-b", branch, str(path), f"origin/{base}")
        added = self._git(repo, *args)
        if added.code != 0:
            raise GitError(added.stderr)

    def remove_worktree(self, repo: Path, path: Path) -> None:
        """Delete the worktree at `path` (and its uncommitted changes); its branch stays."""
        removed = self._git(repo, "worktree", "remove", "--force", str(path))
        if removed.code != 0 and "is not a working tree" not in removed.stderr:
            raise GitError(removed.stderr)
        if removed.code != 0:  # a leftover folder git no longer tracks (pruned, or half removed): delete it
            shutil.rmtree(path)  # symlinks inside are removed, never followed
        self._git(repo, "worktree", "prune")

    def reset_workspace(
        self, workspace: Path, keep: tuple[str, ...] = ("work",), to: str | None = None
    ) -> None:
        """Drop uncommitted code changes (an interrupted run's, or a failed build try's); `to`: also move the
        branch back to that commit (dropping later commits). Never touches the `keep` paths (work/:
        requirements, plans, reports), even where the repo tracks files under them."""
        excludes = tuple(f":(exclude){path}" for path in keep)
        ignores = tuple(arg for path in keep for arg in ("-e", path))
        if self.merging(workspace):
            self._git(workspace, "merge", "--abort")
        for args in (
            ("reset", "-q", *((to,) if to else ())),
            ("checkout", "--", ".", *excludes),
            ("clean", "-fd", *ignores, "--", ".", *excludes),
        ):
            result = self._git(workspace, *args)
            if result.code != 0:
                raise GitError(result.stderr)

    def commit_and_push(
        self,
        workspace: Path,
        branch: str,
        message: str,
        keep_out: tuple[str, ...] = ("work",),
        include: Mapping[str, Path] | None = None,
    ) -> None:
        """Commit everything but `keep_out` paths (shared links) and push. `include` (repo path → file) adds
        files from behind those links, e.g. a ticket's plan and reports from the shared work/ dir."""
        self.commit_all(workspace, message, keep_out, include)
        self.push(workspace, branch)

    def commit_all(
        self,
        workspace: Path,
        message: str,
        keep_out: tuple[str, ...] = ("work",),
        include: Mapping[str, Path] | None = None,
    ) -> None:
        """Commit everything but `keep_out` paths. A merge in progress is concluded by it even when its
        result changes nothing (conflicts resolved to the branch's side): left open, it would block every
        later merge, and the push would be rejected for lacking origin's commits."""
        added = self._git(workspace, "add", "-A")
        if added.code != 0:
            raise GitError(added.stderr)
        self._git(workspace, "reset", "-q", "--", *keep_out)
        for rel, source in (include or {}).items():
            self._stage(workspace, rel, source)
        if self.merging(workspace) or self._git(workspace, "diff", "--cached", "--quiet").code != 0:
            committed = self._git(workspace, *self._identity(workspace), "commit", "-m", message)
            if committed.code != 0:
                raise GitError(committed.stderr or committed.stdout)

    def push(self, workspace: Path, branch: str) -> None:
        pushed = self._git(workspace, "push", "-u", "origin", branch)
        if pushed.code != 0:
            raise GitError(pushed.stderr)

    def snapshot(self, repo: Path, path: Path, base: str) -> None:
        """A read-only checkout of origin's latest `base` at `path` (a detached worktree of `repo`), made or
        moved there now; whatever the clone itself has checked out, changed or committed is not seen."""
        self.fetch(repo)
        if (path / ".git").is_file():
            moved = self._git(path, "checkout", "--detach", "--force", f"origin/{base}")
            if moved.code == 0:
                self._git(path, "clean", "-fdq")
                return
            self.remove_worktree(repo, path)
        path.parent.mkdir(parents=True, exist_ok=True)
        added = self._git(repo, "worktree", "add", "--detach", "--force", str(path), f"origin/{base}")
        if added.code != 0:
            raise GitError(added.stderr)

    def push_as(self, workspace: Path, branch: str) -> None:
        """Push the checked-out commit to origin's `branch` (a branch of its own, e.g. a follow-up)."""
        pushed = self._git(workspace, "push", "origin", f"HEAD:refs/heads/{branch}")
        if pushed.code != 0:
            raise GitError(pushed.stderr)

    def differs(self, workspace: Path, base: str) -> bool:
        """The committed code differs from origin's `base` (as last fetched)."""
        diff = self._git(workspace, "diff", "--quiet", f"origin/{base}", "HEAD", "--")
        if diff.code not in (0, 1):
            raise GitError(diff.stderr)
        return diff.code == 1

    def changed_since_base(self, workspace: Path, base: str) -> set[str] | None:
        """Every path the branch changes from where it left origin's `base` (as last fetched): commits,
        uncommitted edits and new files. None when that base is not known (no origin copy yet)."""
        found = self._git(workspace, "merge-base", f"origin/{base}", "HEAD")
        if found.code != 0 or not found.stdout.strip():
            return None
        diff = self._git(workspace, "diff", "--name-only", found.stdout.strip(), "--")
        new = self._git(workspace, "ls-files", "--others", "--exclude-standard")
        if diff.code != 0 or new.code != 0:
            raise GitError(diff.stderr or new.stderr)
        return set(diff.stdout.split()) | set(new.stdout.split())

    def _stage(self, workspace: Path, rel: str, source: Path, env: Mapping[str, str] | None = None) -> None:
        """Put `source`'s content into the index at `rel`, whatever the checkout has there."""
        blob = self._git(workspace, "hash-object", "-w", "--", str(source))
        if blob.code != 0:
            raise GitError(blob.stderr)
        info = f"100644,{blob.stdout.strip()},{rel}"
        staged = self._git(workspace, "update-index", "--add", "--cacheinfo", info, env=env)
        if staged.code != 0:
            raise GitError(staged.stderr)

    def publish(self, workspace: Path, publication: "Publication") -> bool:
        """Commit the publication's files onto origin's branch, else onto a new branch from origin's base, and
        push it. Built in a scratch index, so the checkout, its branch and its uncommitted files stay as they
        are. False when the branch already had exactly these files (nothing pushed)."""
        branch, base, files, folder = (
            publication.branch,
            publication.base,
            publication.files,
            publication.folder,
        )
        self.fetch(workspace)
        exists = self._has_ref(workspace, f"refs/remotes/origin/{branch}")
        parent = self._rev(workspace, f"origin/{branch if exists else base}^{{commit}}")
        with tempfile.TemporaryDirectory() as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            self._check(self._git(workspace, "read-tree", parent, env=env))
            listed = self._git(workspace, "ls-files", "--", folder, env=env)
            self._check(listed)
            for rel in set(listed.stdout.splitlines()) - set(files):
                self._check(self._git(workspace, "update-index", "--force-remove", "--", rel, env=env))
            for rel, source in files.items():
                self._stage(workspace, rel, source, env)
            tree = self._git(workspace, "write-tree", env=env)
            self._check(tree)
        if tree.stdout.strip() == self._rev(workspace, f"{parent}^{{tree}}"):
            return False
        made = self._git(
            workspace,
            *self._identity(workspace),
            "commit-tree",
            tree.stdout.strip(),
            "-p",
            parent,
            "-m",
            publication.message,
        )
        self._check(made)
        self._check(self._git(workspace, "push", "origin", f"{made.stdout.strip()}:refs/heads/{branch}"))
        self.fetch(workspace)
        return True

    def _rev(self, workspace: Path, ref: str) -> str:
        result = self._git(workspace, "rev-parse", "--verify", "--quiet", ref)
        self._check(result)
        return result.stdout.strip()

    @staticmethod
    def _check(result: CommandResult) -> None:
        if result.code != 0:
            raise GitError(result.stderr or result.stdout)

    def has_origin_branch(self, workspace: Path, branch: str) -> bool:
        """origin's `branch` as last fetched."""
        return self._has_ref(workspace, f"refs/remotes/origin/{branch}")

    def delete_remote_branch(self, workspace: Path, branch: str) -> None:
        if self.has_origin_branch(workspace, branch):
            self._check(self._git(workspace, "push", "origin", "--delete", branch))

    def unpushed(self, workspace: Path, branch: str, base: str) -> int:
        """Local commits on `branch` not on origin's `branch` (else, before its first push, not on `base`)."""
        upstream = branch if self.has_origin_branch(workspace, branch) else base
        result = self._git(workspace, "rev-list", "--count", f"origin/{upstream}..{branch}")
        return int(result.stdout.strip()) if result.code == 0 and result.stdout.strip().isdigit() else 0

    def move_unpushed(self, workspace: Path, branch: str, target: Path) -> int:
        """Commits the checked-out `branch` has that origin lacks move to the branch checked out at `target`
        (replayed there with the configured author), and `branch` goes back to origin's tip. Their count."""
        count = self.ahead(workspace, branch)
        if count == 0:
            return 0
        picked = self._git(target, *self._identity(target), "cherry-pick", f"origin/{branch}..{branch}")
        if picked.code != 0:
            self._git(target, "cherry-pick", "--abort")
            raise GitError(picked.stderr or picked.stdout)
        amend = "git commit --amend --no-edit --reset-author"
        reauthored = self._git(target, *self._identity(target), "rebase", f"HEAD~{count}", "--exec", amend)
        if reauthored.code != 0:
            self._git(target, "rebase", "--abort")
            raise GitError(reauthored.stderr or reauthored.stdout)
        self._check(self._git(workspace, "reset", "-q", "--keep", f"origin/{branch}"))
        return count

    def file_versions(self, cwd: Path, path: str, limit: int, ref: str = "HEAD") -> list[FileVersion]:
        result = self._git(cwd, "log", f"-n{limit}", "--format=%H%x09%cI%x09%s", ref, "--", path)
        if result.code != 0:
            raise GitError(result.stderr)
        versions: list[FileVersion] = []
        for line in result.stdout.splitlines():
            sha, _, rest = line.partition("\t")
            saved_at, _, message = rest.partition("\t")
            versions.append(FileVersion(sha, saved_at, message))
        return versions

    def commit_file(self, cwd: Path, path: str, message: str) -> None:
        committed = self._git(cwd, *self._identity(cwd), "commit", "-m", message, "--", path)
        if committed.code != 0:
            raise GitError(committed.stderr or committed.stdout)

    def restore_file(self, cwd: Path, version: str, path: str) -> None:
        restored = self._git(cwd, "checkout", version, "--", path)
        if restored.code != 0:
            raise GitError(restored.stderr)

    # ---------- the default branch, for architecture runs ----------
    def dirty_paths(self, workspace: Path) -> list[str]:
        """Uncommitted changes outside work/ (a ticket's work in progress)."""
        result = self._git(workspace, "status", "--porcelain", "--", ".", ":(exclude)work")
        if result.code != 0:
            raise GitError(result.stderr)
        return [line[3:] for line in result.stdout.splitlines() if line.strip()]

    def remote_has_branch(self, workspace: Path, branch: str) -> bool:
        """origin answers and has `branch` (asks the remote now, so it also checks the git credentials)."""
        listed = self._git(workspace, "ls-remote", "--exit-code", "--heads", "origin", branch)
        if listed.code not in (0, 2):
            raise GitError(listed.stderr)
        return listed.code == 0

    def head(self, workspace: Path) -> str | None:
        """The commit checked out; None in a repo with no commits yet."""
        result = self._git(workspace, "rev-parse", "--verify", "-q", "HEAD")
        return result.stdout.strip() if result.code == 0 and result.stdout.strip() else None

    def count_since(self, workspace: Path, start: str) -> int:
        """Commits on HEAD since `start` (0 when HEAD is `start` or `start` is unknown)."""
        result = self._git(workspace, "rev-list", "--count", f"{start}..HEAD")
        return int(result.stdout.strip()) if result.code == 0 and result.stdout.strip() else 0

    def ahead_of_origin(self, workspace: Path) -> int | None:
        """Local commits of the checked-out branch not on origin; None when origin has no such branch."""
        branch = self.current_branch(workspace)
        if branch == "HEAD" or not self._has_ref(workspace, f"refs/remotes/origin/{branch}"):
            return None
        result = self._git(workspace, "rev-list", "--count", f"origin/{branch}..HEAD")
        return int(result.stdout.strip()) if result.code == 0 and result.stdout.strip() else None

    def current_branch(self, workspace: Path) -> str:
        result = self._git(workspace, "rev-parse", "--abbrev-ref", "HEAD")
        if result.code != 0:
            raise GitError(result.stderr)
        return result.stdout.strip()

    def fast_forward(self, workspace: Path, branch: str) -> bool:
        """Move the checked-out branch to origin's `branch` (as last fetched); False if it has diverged."""
        return self._git(workspace, "merge", "--ff-only", f"origin/{branch}").code == 0

    def fetch(self, workspace: Path) -> None:
        fetched = self._git(workspace, "fetch", "origin")
        if fetched.code != 0:
            raise GitError(fetched.stderr)

    def fetch_branch(self, workspace: Path, branch: str) -> bool:
        """Fetch origin's `branch` into `origin/<branch>` by an explicit refspec, so it is current whatever
        the clone's own fetch refspec (a single-branch clone, a remote added by hand). False: origin has no
        such branch (its stale tracking ref is dropped)."""
        refspec = f"+refs/heads/{branch}:refs/remotes/origin/{branch}"
        fetched = self._git(workspace, "fetch", "origin", refspec)
        if fetched.code == 0:
            return True
        if "couldn't find remote ref" in fetched.stderr.lower():
            self._git(workspace, "update-ref", "-d", f"refs/remotes/origin/{branch}")
            return False
        raise GitError(fetched.stderr)

    def branch_digest(self, workspace: Path, branch: str, base: str, limit: int) -> str | None:
        """What origin's `branch` adds to origin's `base`: its commits, changed files and diff (cut at `limit`
        characters), as markdown; None when origin has no such branch."""
        if not self.fetch_branch(workspace, branch) or not self.fetch_branch(workspace, base):
            return None
        span = f"origin/{base}...origin/{branch}"
        log = self._git(workspace, "log", "--format=- %h %s (%an)", f"origin/{base}..origin/{branch}")
        files = self._git(workspace, "diff", "--stat", span)
        diff = self._git(workspace, "diff", span)
        for result in (log, files, diff):
            self._check(result)
        text = diff.stdout
        cut = f"\n… (cut at {limit} characters of {len(text)})\n" if len(text) > limit else ""
        return (
            f"## Commits\n\n{log.stdout.strip() or '(none yet)'}\n\n"
            f"## Files changed\n\n```\n{files.stdout.rstrip()}\n```\n\n"
            f"## Diff\n\n```diff\n{text[:limit].rstrip()}\n```\n{cut}"
        )

    def behind(self, workspace: Path, base: str) -> bool:
        """origin's `base` (fetched now) has commits the checked-out branch lacks."""
        self.fetch(workspace)
        target = f"origin/{base}"
        if not self._has_ref(workspace, target):
            return False
        return self._git(workspace, "merge-base", "--is-ancestor", target, "HEAD").code != 0

    def changed_tracked(self, workspace: Path) -> list[str]:
        """Tracked files with uncommitted changes outside work/; untracked files (dependency links, new files
        of a build in progress) do not count."""
        result = self._git(
            workspace, "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)work"
        )
        if result.code != 0:
            raise GitError(result.stderr)
        return [line[3:] for line in result.stdout.splitlines() if line.strip()]

    def has_tracked(self, workspace: Path, path: str) -> bool:
        return bool(self._git(workspace, "ls-files", "--", path).stdout.strip())

    def behind_count(self, workspace: Path, base: str) -> int | None:
        """Commits on origin's `base` (as last fetched) that the checked-out branch lacks; None if unknown."""
        result = self._git(workspace, "rev-list", "--count", f"HEAD..origin/{base}")
        return int(result.stdout.strip()) if result.code == 0 and result.stdout.strip().isdigit() else None

    def restore(self, workspace: Path, path: str) -> None:
        """Check `path` out again as committed (e.g. tracked files hidden behind a link)."""
        restored = self._git(workspace, "checkout", "--", path)
        if restored.code != 0:
            raise GitError(restored.stderr)

    def merge_clean(self, workspace: Path, base: str, keep_conflicts: bool = False) -> list[str]:
        """Merge origin's `base`; returns the conflicting files ([]: merged). On a conflict the merge is
        aborted (`keep_conflicts`: left in progress, conflict markers in the files, for a fix pass to
        resolve). Any other failure raises GitError."""
        merged = self._git(workspace, *self._identity(workspace), "merge", "--no-edit", f"origin/{base}")
        if merged.code == 0:
            return []
        files = self.unmerged(workspace)
        if not keep_conflicts or not files:
            self._git(workspace, "merge", "--abort")
        if not files:
            raise GitError(merged.stderr or merged.stdout)
        return files

    def merging(self, workspace: Path) -> bool:
        """A merge is in progress (MERGE_HEAD set): its conflicts wait for Build."""
        return self._has_ref(workspace, "MERGE_HEAD")

    def restart_point(self, workspace: Path, branch: str, base: str) -> str | None:
        """Where a full rebuild starts: the branch as pushed (origin's `branch`), else, before any push, the
        latest `base` commit merged into it (nothing of earlier build tries); None if neither is known."""
        if self._has_ref(workspace, f"origin/{branch}"):
            return f"origin/{branch}"
        found = self._git(workspace, "merge-base", "HEAD", f"origin/{base}")
        return found.stdout.strip() or None if found.code == 0 else None

    def unmerged(self, workspace: Path) -> list[str]:
        """Files of a merge in progress that still have conflicts git has not seen resolved."""
        result = self._git(workspace, "diff", "--name-only", "--diff-filter=U")
        return result.stdout.split() if result.code == 0 else []

    def conflicts(self, workspace: Path, base: str) -> list[str]:
        """The files that would conflict merging origin's `base` (fetched now) into HEAD; the worktree is not
        touched (git merge-tree)."""
        self.fetch(workspace)
        if not self._has_ref(workspace, f"origin/{base}"):
            return []
        result = self._git(
            workspace, "merge-tree", "--write-tree", "--name-only", "--no-messages", "HEAD", f"origin/{base}"
        )
        if result.code != 1:  # 0: clean; >1: could not tell
            return []
        return [line for line in result.stdout.splitlines()[1:] if line.strip()]

    def has_markers(self, workspace: Path, files: list[str]) -> list[str]:
        """Those of `files` that still hold a conflict marker line."""
        found = (
            self._git(workspace, "grep", "-l", "-E", "^(<<<<<<<|>>>>>>>) ", "--", *files) if files else None
        )
        return found.stdout.split() if found is not None and found.code == 0 else []

    def ahead(self, workspace: Path, branch: str) -> int:
        """Local commits on `branch` not yet on origin."""
        result = self._git(workspace, "rev-list", "--count", f"origin/{branch}..{branch}")
        return int(result.stdout.strip()) if result.code == 0 and result.stdout.strip() else 0

    def checkout_latest(self, workspace: Path, branch: str) -> None:
        """Check out `branch` at origin's tip (left as is on a repo with no commits yet)."""
        self.fetch(workspace)
        if not self._has_ref(workspace, f"refs/remotes/origin/{branch}"):
            return
        checkout = self._git(workspace, "checkout", "-B", branch, f"origin/{branch}")
        if checkout.code != 0:
            raise GitError(checkout.stderr)

    def changed_files(self, workspace: Path) -> list[str]:
        """Every path with an uncommitted change (new, edited, deleted; both names of a rename)."""
        status = self._git(workspace, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        if status.code != 0:
            raise GitError(status.stderr)
        entries = status.stdout.split("\0")
        paths: list[str] = []
        i = 0
        while i < len(entries):
            entry = entries[i]
            if len(entry) > 3:
                paths.append(entry[3:])
                if entry[0] in "RC":  # a rename's or copy's old name follows
                    i += 1
                    paths.append(entries[i])
            i += 1
        return paths

    def commit_files(self, workspace: Path, files: list[str], message: str) -> bool:
        """Commit the changes of `files` only; False when there was nothing to commit."""
        if not files:
            return False
        added = self._git(workspace, "add", "-A", "--", *files)
        if added.code != 0:
            raise GitError(added.stderr)
        if self._git(workspace, "diff", "--cached", "--quiet").code == 0:
            return False
        committed = self._git(workspace, *self._identity(workspace), "commit", "-m", message)
        if committed.code != 0:
            raise GitError(committed.stderr or committed.stdout)
        return True

    def commit_dir(self, workspace: Path, path: str, message: str) -> bool:
        """Commit every change under `path` only; False when there was nothing to commit."""
        tracked = self._git(workspace, "ls-files", "--", path).stdout.strip()
        if not (workspace / path).exists() and not tracked:
            return False
        return self.commit_files(workspace, [path], message)

    def push_latest(self, workspace: Path, branch: str) -> None:
        """Replay local commits of `branch` on origin's tip and push them."""
        self.fetch(workspace)
        if self._has_ref(workspace, f"refs/remotes/origin/{branch}"):
            rebased = self._git(workspace, *self._identity(workspace), "rebase", f"origin/{branch}", branch)
            if rebased.code != 0:
                self._git(workspace, "rebase", "--abort")
                raise GitError(rebased.stderr or rebased.stdout)
        pushed = self._git(workspace, "push", "-u", "origin", branch)
        if pushed.code != 0:
            raise GitError(pushed.stderr)

    def tree_files(self, workspace: Path, ref: str, path: str) -> list[str]:
        result = self._git(workspace, "ls-tree", "-r", "--name-only", ref, "--", path)
        if result.code != 0:
            raise GitError(result.stderr)
        return result.stdout.splitlines()

    def show_file(self, workspace: Path, ref: str, path: str) -> str | None:
        result = self._git(workspace, "show", f"{ref}:{path}")
        return result.stdout if result.code == 0 else None

    def file_diff(self, workspace: Path, version: str, path: str) -> str:
        """What one commit changed in `path`."""
        result = self._git(workspace, "show", "--format=", "--no-color", version, "--", path)
        if result.code != 0:
            raise GitError(result.stderr)
        return result.stdout

    def state_lines(self, workspace: Path, branch: str, base: str) -> list[str]:
        """How a ticket's branch stands, for a troubleshooting report; read-only, as of the last fetch: HEAD,
        origin's copy, commits ahead/behind, a merge in progress, uncommitted files, the latest commits."""

        def out(*args: str) -> str:
            result = self._git(workspace, *args)
            return result.stdout.strip() if result.code == 0 else f"(git {args[0]} failed)"

        head = out("rev-parse", "--abbrev-ref", "HEAD")
        ahead = out("rev-list", "--count", f"origin/{branch}..HEAD")
        behind = out("rev-list", "--count", f"HEAD..origin/{base}")
        lines = [
            f"- checked out: {head} at {out('log', '-1', '--format=%h %s')}",
            f"- origin/{branch}: {out('log', '-1', '--format=%h %s', f'origin/{branch}', '--')}",
            f"- local commits not on origin/{branch}: {ahead}",
            f"- commits on origin/{base} the branch lacks: {behind}",
            f"- merge in progress: {'yes' if self.merging(workspace) else 'no'}",
        ]
        status = out("status", "--porcelain", "--", ".", ":(exclude)work").splitlines()
        lines.append(f"- uncommitted files: {len(status)}")
        lines += [f"  - {line}" for line in status[:30]]
        lines.append("- latest commits:")
        lines += [f"  - {line}" for line in out("log", "-8", "--format=%h %ad %s", "--date=iso").splitlines()]
        return lines
