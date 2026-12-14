import logging
import re
import shutil
from pathlib import Path

from limo.projects.models import Project, Repo
from limo.projects.ticket_repos import ProjectRepos
from limo.vcs.git import GitError, GitOps
from limo.vcs.ticket_branches import ContinuedBranch, TicketBranchRepo

log = logging.getLogger(__name__)

WORK = "work"
# Installed dependencies a fresh checkout lacks; linked from the project workspace when it has them.
DEPENDENCY_DIRS = ("node_modules", "ui/node_modules")
# Links in a worktree that are never committed.
LINKED = (WORK, *DEPENDENCY_DIRS)
# Kept when a worktree is reset for a full rebuild: the links, and ADR records the plan wrote.
KEEP_ON_RESET = (*LINKED, "context/adr")
# Marks a multi-repo plan view (limo.vcs.views): the agent tools accept paths through each of its links.
VIEW_MARKER = ".limo-view"
# Where a multi-repo plan leaves a new ADR record until the ticket's worktree in that repo exists.
PENDING_ADRS = "adr"


def ticket_workspace(root: Path, project: str, ticket: str) -> Path:
    """Where a ticket's worktree lives: `<root>/<project>/<ticket>`."""
    return root / project / ticket


def stage_workspace(
    root: Path | None, project: Project, agent: str, ticket: str | None, views: Path | None = None
) -> Path:
    """Where a run works: a multi-repo plan in its view (when the runner made one); a ticket's stages in its
    worktree once the runner made it; spec, architecture and a ticket without a worktree yet in the project
    workspace."""
    if views is not None and agent == "plan" and ticket is not None:
        view = views / project.name / ticket
        if (view / VIEW_MARKER).is_file():
            return view
    if root is not None and ticket is not None and agent not in ("spec", "architecture"):
        path = ticket_workspace(root, project.name, ticket)
        if path.is_dir():
            return path
    return Path(project.workspace)


def architecture_workspace(root: Path, project_id: str, repo: str) -> Path:
    """Where a repo's architecture runs work: a worktree on its open architecture branch."""
    return root / project_id / repo


def ticket_branch(ticket: str) -> str:
    return f"limo/{ticket}"


def worktree_repo(path: Path) -> Path | None:
    """The repo workspace a worktree was made from (its `.git` file names `<repo>/.git/worktrees/<n>`)."""
    marker = path / ".git"
    if not marker.is_file():
        return None
    text = marker.read_text(errors="ignore").strip()
    gitdir = Path(text.removeprefix("gitdir:").strip())
    return gitdir.parent.parent.parent if gitdir.parent.name == "worktrees" else None


class TicketWorkspaces:
    """One git worktree per ticket, in the repo its plan names (else the project's first repo), on branch
    `limo/<ticket>` from that repo's default branch, so tickets never share uncommitted code. Its `work/` is a
    link to the project's shared work/ dir (requirements, plans, reports), and installed dependencies
    (`DEPENDENCY_DIRS`) link to the repo workspace's, so tools like tsc and eslint run there. Removed once the
    ticket is done or abandoned."""

    def __init__(
        self, git: GitOps, root: Path, repos: ProjectRepos, branches: TicketBranchRepo | None = None
    ) -> None:
        self._git = git
        self._root = root
        self._repos = repos
        self._branches = branches

    def continued(self, project: Project, ticket: str) -> ContinuedBranch | None:
        """The branch already started on the ticket's imported issue that it continues, or None."""
        return self._branches.get(project.id, ticket) if self._branches is not None else None

    def branch(self, project: Project, ticket: str) -> str:
        """The ticket's branch: the one it continues, else `limo/<ticket>`."""
        continued = self.continued(project, ticket)
        return continued.branch if continued is not None else ticket_branch(ticket)

    def path(self, project: Project, ticket: str) -> Path:
        return ticket_workspace(self._root, project.name, ticket)

    def repo(self, project: Project, ticket: str) -> Repo:
        return self._repos.for_ticket(project, ticket)

    def ensure(self, project: Project, ticket: str) -> Path:
        """The ticket's worktree, created on first use (again when its plan moved it to another repo);
        dependency links are refreshed on every call."""
        path = self.path(project, ticket)
        repo = self.repo(project, ticket)
        made_from = worktree_repo(path)
        if made_from is not None and made_from.resolve() != Path(repo.workspace).resolve():
            self.remove(project, ticket)
        if not path.is_dir():
            self._create(project, repo, path, ticket)
        link_dependencies(Path(repo.workspace), path)
        return path

    def _create(self, project: Project, repo: Repo, path: Path, ticket: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._git.add_worktree(Path(repo.workspace), path, self.branch(project, ticket), repo.default_branch)
        shared = Path(project.workspace) / WORK
        link = path / WORK
        if link.is_dir() and not link.is_symlink():
            shutil.rmtree(link)  # the checkout's copy of tracked work/ files; the shared dir is the source
        if not link.is_symlink():
            shared.mkdir(exist_ok=True)
            link.symlink_to(shared, target_is_directory=True)
        _take_pending_adrs(shared / PENDING_ADRS / repo.name, path / "context" / "adr", ticket)

    def catch_up(self, project: Project, ticket: str, keep_conflicts: bool = False) -> list[str]:
        """Merge origin's copy of the ticket's branch (commits pushed to the MR branch by others: a reviewer's
        suggestion, a rebase on the host), then the latest default branch (fetched now; offline raises
        GitError), into the ticket's branch when it is behind, so no stage works on old code and the push is a
        fast-forward. Uncommitted code of earlier tries (new files
        too) is committed first; a full rebuild drops it again (see `reset`). A conflict: `keep_conflicts`
        leaves the merge in progress, its markers in the files, for Build to resolve; else the merge is
        aborted (the MR's check sends the conflict to Build). A merge already in progress is left to Build.
        Returns the conflicting files. The work/ link hides tracked work/ files, which git would see as
        deleted, so they are checked out for the merge and the link put back."""
        path = self.path(project, ticket)
        if not path.is_dir():
            return []
        if self._git.merging(path):
            return self._git.unmerged(path)
        base = self.repo(project, ticket).default_branch
        own = self.branch(project, ticket)
        refs = [ref for ref in (own, base) if self._behind(path, ref, own)]
        if not refs:
            return []
        self._git.commit_all(path, f"Limo: work in progress before merging origin/{refs[0]}", LINKED)
        link = path / WORK
        if link.is_symlink():
            link.unlink()
        try:
            if self._git.has_tracked(path, WORK):
                self._git.restore(path, WORK)
            for ref in refs:
                files = self._git.merge_clean(path, ref, keep_conflicts)
                if files:
                    log.warning("%s: conflicts merging origin/%s: %s", ticket, ref, ", ".join(files))
                    return files
            return []
        finally:
            if link.is_dir() and not link.is_symlink():
                shutil.rmtree(link)
            if not link.is_symlink():
                link.symlink_to(Path(project.workspace) / WORK, target_is_directory=True)

    def refresh_repos(self, project: Project) -> None:
        """Bring every repo clone of the project up to origin's default branch before a plan reads it (plans
        views read a checkout of origin's latest default branch; spec and guide read the clone). Fast-forward
        only, on the default branch; local changes stay (git refuses only when an incoming change would
        overwrite one): a clone with Limo's local edits must not stay behind for good."""
        for repo in self._repos.all(project):
            workspace = Path(repo.workspace)
            try:
                self._git.fetch(workspace)
                if self._git.current_branch(workspace) != repo.default_branch:
                    continue
                if not self._git.fast_forward(workspace, repo.default_branch):
                    log.warning(
                        "%s: clone not fast-forwarded to origin/%s (local commits, or local changes in files"
                        " that changed upstream)",
                        repo.name,
                        repo.default_branch,
                    )
            except GitError as e:
                log.warning("%s: clone not updated before plan: %s", repo.name, e)

    def behind_remote(self, project: Project, ticket: str) -> bool:
        """origin's copy of the ticket's branch has commits the worktree lacks: a push would be rejected."""
        path = self.path(project, ticket)
        own = self.branch(project, ticket)
        return path.is_dir() and self._behind(path, own, own)

    def behind_base(self, project: Project, ticket: str) -> bool:
        """The latest default branch (fetched now) has commits the ticket's branch lacks: the MR cannot
        fast-forward and is not tested against the newest code."""
        path = self.path(project, ticket)
        return path.is_dir() and self._git.behind(path, self.repo(project, ticket).default_branch)

    def untouched(self, project: Project, ticket: str, files: set[str]) -> list[str]:
        """Those of `files` the ticket's branch leaves as they are on the default branch (none when its
        worktree or base is not known)."""
        path = self.path(project, ticket)
        if not files or not path.is_dir():
            return []
        changed = self._git.changed_since_base(path, self.repo(project, ticket).default_branch)
        return [] if changed is None else sorted(files - changed)

    def _behind(self, path: Path, ref: str, own: str) -> bool:
        """origin's `ref` (fetched now) has commits HEAD lacks; the ticket's own branch (`own`) is fetched by
        name."""
        if ref == own and not self._git.fetch_branch(path, ref):
            return False
        return self._git.behind(path, ref)

    def state_lines(self, project: Project, ticket: str) -> list[str]:
        """The ticket's branch as a troubleshooting report shows it (read-only; no fetch)."""
        path = self.path(project, ticket)
        if not path.is_dir():
            return ["- no worktree for this ticket on disk"]
        branch = self.branch(project, ticket)
        return [
            f"- worktree: {path}",
            *self._git.state_lines(path, branch, self.repo(project, ticket).default_branch),
        ]

    def digest(self, project: Project, ticket: str, limit: int) -> str | None:
        """What the ticket's pushed branch adds to the default branch (commits, files, diff cut at `limit`);
        None without a worktree or a pushed branch."""
        path = self.path(project, ticket)
        if not path.is_dir():
            return None
        base = self.repo(project, ticket).default_branch
        return self._git.branch_digest(path, self.branch(project, ticket), base, limit)

    def conflicts(self, project: Project, ticket: str) -> list[str]:
        """The files that conflict merging the latest default branch into the ticket's branch; a missing
        worktree is made again from the branch first (an MR in review must still be checked)."""
        path = self.ensure(project, ticket)
        return self._git.conflicts(path, self.repo(project, ticket).default_branch)

    def freshness(self, project: Project, ticket: str) -> str | None:
        """One line on how the ticket's branch stands against the default branch; None without a worktree."""
        path = self.path(project, ticket)
        if not path.is_dir():
            return None
        base = self.repo(project, ticket).default_branch
        behind = self._git.behind_count(path, base)
        branch = self.branch(project, ticket)
        if behind is None:
            return f"{branch}: not compared with origin/{base}"
        if behind == 0:
            return f"{branch}: up to date with origin/{base}"
        return (
            f"{branch}: {behind} commits behind origin/{base} (merge not clean or code uncommitted):"
            " code merged on the default branch since may be missing from this checkout"
        )

    def reset(self, project: Project, ticket: str) -> None:
        """Drop the code of earlier build tries so a full rebuild starts clean: the branch goes back to what
        was pushed (before any push: the latest default branch merged into it), since `catch_up` commits a
        try's code before merging; work/, ADR records and dependency links stay."""
        path = self.path(project, ticket)
        if path.is_dir():
            self._git.fetch(path)
            base = self.repo(project, ticket).default_branch
            to = self._git.restart_point(path, self.branch(project, ticket), base)
            self._git.reset_workspace(path, KEEP_ON_RESET, to)
            link_dependencies(Path(self.repo(project, ticket).workspace), path)

    def remove(self, project: Project, ticket: str) -> None:
        path = self.path(project, ticket)
        if not path.is_dir():
            return
        repo = worktree_repo(path) or Path(project.workspace)
        for name in LINKED:  # unlink first: removing the worktree must never reach the shared dirs
            if (path / name).is_symlink():
                (path / name).unlink()
        self._git.remove_worktree(repo, path)

    def tickets(self, project: Project) -> list[str]:
        """Tickets that have a worktree."""
        base = self._root / project.name
        return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def link_dependencies(repo: Path, path: Path) -> None:
    for name in DEPENDENCY_DIRS:
        source, link = repo / name, path / name
        if source.is_dir() and not link.exists() and not link.is_symlink() and link.parent.is_dir():
            link.symlink_to(source, target_is_directory=True)


def _take_pending_adrs(pending: Path, target: Path, ticket: str) -> None:
    """Move the ADR records a multi-repo plan left for this repo and this ticket (`source: TKT-n`) into the
    new worktree's context/adr/. Another ticket's records stay pending for its own worktree: taking every
    record put TKT-2's ADR into TKT-6's MR."""
    if not pending.is_dir():
        return
    owner = re.compile(rf"^source:\s*{re.escape(ticket)}(?![\w-])", re.M)
    for record in sorted(pending.glob("*.md")):
        if not owner.search(record.read_text()) or (target / record.name).exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        shutil.move(record, target / record.name)
