import shutil
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from limo.common.errors import Conflict, ExternalError, NotFound, Unprocessable
from limo.hosts.ports import HostError, HostProject, RepoAccess
from limo.projects.cloning import Cloner
from limo.projects.models import (
    AutoMerge,
    AutoMergeBody,
    CommitAuthor,
    CommitAuthorBody,
    ConnectionCheck,
    ConnectionReport,
    DefaultBranchBody,
    Labels,
    LabelsBody,
    Project,
    Repo,
    RepoCheckIn,
    RepoIn,
    Reviewers,
    ReviewersBody,
    SyncResult,
)
from limo.projects.repo import ProjectRepo, RepoRepo
from limo.projects.reviewers import AutoMergeRepo, LabelRepo, ReviewerRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.vcs.git import GitError, GitOps


class ActiveRuns(Protocol):
    def active_runs(self) -> list[tuple[str, str, str | None]]:
        """(run id, project id, ticket) of every queued or running run."""
        ...


@dataclass(frozen=True)
class AdminStores:
    projects: ProjectRepo
    repos: RepoRepo
    runs: ActiveRuns
    reviewers: ReviewerRepo | None = None
    labels: LabelRepo | None = None
    auto_merge: AutoMergeRepo | None = None


@dataclass(frozen=True)
class AdminPaths:
    tickets_dir: Path  # ticket worktrees: <tickets_dir>/<project>/<ticket>
    repos_dir: Path  # more repos: <repos_dir>/<project>/<repo>
    architecture_dir: Path | None = None  # architecture worktrees: <architecture_dir>/<project id>/<repo>


class ProjectAdmin:
    """Repo settings of a project: add and remove repos, check a repo's connection, sync its workspace, change
    its default branch and commit author, remove the project. Workspace changes hold the workspace lock and
    are refused while the project has a run."""

    def __init__(  # noqa: PLR0913
        self,
        stores: AdminStores,
        git: GitOps,
        cloner: Cloner,
        host: RepoAccess,
        lock: threading.RLock,
        paths: AdminPaths,
    ) -> None:
        self._stores = stores
        self._repos = ProjectRepos(stores.repos)
        self._git = git
        self._cloner = cloner
        self._host = host
        self._lock = lock
        self._paths = paths

    def list_repos(self, name: str) -> list[Repo]:
        return self._repos.all(self._get(name))

    def add_repo(self, name: str, body: RepoIn) -> Repo:
        with self._lock:
            project = self._get(name)
            if body.name == "work":  # a multi-repo plan view links the shared work/ dir under that name
                raise Unprocessable("reserved_name", "a repo cannot be called work")
            if any(r.name == body.name for r in self._repos.all(project)):
                raise Conflict("repo_exists", f"repo {body.name} already exists")
            path = self._paths.repos_dir / project.name / body.name
            branch = self._cloner.clone(body.git_url, path)
            repo = Repo(
                name=body.name,
                git_url=body.git_url,
                host=body.host,
                default_branch=branch,
                workspace=str(path),
                created_at=datetime.now(UTC).isoformat(),
            )
            self._stores.repos.insert(project.id, repo)
        return repo

    def remove_repo(self, name: str, repo_name: str) -> None:
        with self._lock:
            project = self._idle(name)
            repo = self._repos.get(project, repo_name)
            if repo.primary:
                raise Conflict("primary_repo", "the project's first repo goes only with the project")
            if self._in_use(project, repo):
                raise Conflict("repo_in_use", f"a ticket is still working in {repo_name}")
            self._stores.repos.delete(project.id, repo_name)
            if self._stores.reviewers is not None:
                self._stores.reviewers.set(project.id, repo_name, [])
            if self._stores.labels is not None:
                self._stores.labels.set(project.id, repo_name, [])
            if self._stores.auto_merge is not None:
                self._stores.auto_merge.set(project.id, repo_name, False)
            shutil.rmtree(repo.workspace, ignore_errors=True)
            if self._paths.architecture_dir is not None:
                shutil.rmtree(self._paths.architecture_dir / project.id / repo_name, ignore_errors=True)

    def check(self, body: RepoCheckIn) -> ConnectionReport:
        """Test a repo before adding it: git reaches it, the host API sees it, the token may push."""
        ok, detail = self._cloner.reachable(body.git_url, self._paths.repos_dir)
        checks = [
            ConnectionCheck(name="git", ok=ok, detail=detail),
            *self._check_host(body.git_url, body.host),
        ]
        return ConnectionReport(ok=all(c.ok for c in checks), checks=checks)

    def connection(self, name: str, repo_name: str) -> ConnectionReport:
        repo = self._repos.get(self._get(name), repo_name)
        checks = [self._check_git(repo), *self._check_host(repo.git_url, repo.host)]
        return ConnectionReport(ok=all(c.ok for c in checks), checks=checks)

    def sync(self, name: str, repo_name: str) -> SyncResult:
        with self._lock:
            repo = self._repos.get(self._idle(name), repo_name)
            workspace = Path(repo.workspace)
            try:
                self._git.fetch(workspace)
                if self._git.current_branch(workspace) != repo.default_branch:
                    raise Conflict("workspace_off_branch", f"workspace is not on {repo.default_branch}")
                self._clean(workspace)
                pulled = self._git.behind_count(workspace, repo.default_branch) or 0
                if not self._git.fast_forward(workspace, repo.default_branch):
                    raise Conflict("not_fast_forward", "workspace has commits that are not on origin")
            except GitError as e:
                raise ExternalError("git_failed", "could not sync the workspace with origin") from e
        return SyncResult(default_branch=repo.default_branch, pulled=pulled)

    def set_default_branch(self, name: str, repo_name: str, body: DefaultBranchBody) -> Repo:
        with self._lock:
            project = self._idle(name)
            repo = self._repos.get(project, repo_name)
            workspace = Path(repo.workspace)
            try:
                if not self._git.remote_has_branch(workspace, body.branch):
                    raise Unprocessable("branch_not_found", f"origin has no branch {body.branch}")
                self._clean(workspace)
                self._git.checkout_latest(workspace, body.branch)
            except GitError as e:
                raise ExternalError("git_failed", f"could not check out {body.branch}") from e
            if repo.primary:
                self._stores.projects.set_default_branch(name, body.branch)
            else:
                self._stores.repos.set_default_branch(project.id, repo_name, body.branch)
        return self._repos.get(self._get(name), repo_name)

    def commit_author(self, name: str, repo_name: str) -> CommitAuthor:
        repo = self._repos.get(self._get(name), repo_name)
        try:
            author = self._git.commit_author(Path(repo.workspace))
        except GitError as e:
            raise ExternalError("git_failed", "could not read the repo's git config") from e
        return CommitAuthor(name=author.name, email=author.email, scope=author.scope)

    def set_commit_author(self, name: str, repo_name: str, body: CommitAuthorBody) -> CommitAuthor:
        """The author of the commits Limo makes in this repo and its ticket worktrees (they share its git
        config). A host may refuse a push whose author is not a member, so this is the user's own identity."""
        with self._lock:
            repo = self._repos.get(self._get(name), repo_name)
            try:
                self._git.set_commit_author(Path(repo.workspace), body.name.strip(), body.email)
            except GitError as e:
                raise ExternalError("git_failed", "could not save the repo's git config") from e
        return self.commit_author(name, repo_name)

    def reviewers(self, name: str, repo_name: str) -> Reviewers:
        project = self._get(name)
        self._repos.get(project, repo_name)
        found = [] if self._stores.reviewers is None else self._stores.reviewers.get(project.id, repo_name)
        return Reviewers(reviewers=found)

    def set_reviewers(self, name: str, repo_name: str, body: ReviewersBody) -> Reviewers:
        """Who is asked to review and approve this repo's MRs (with whoever commented); empty: commenters."""
        project = self._get(name)
        self._repos.get(project, repo_name)
        logins = list(dict.fromkeys(r.removeprefix("@") for r in body.reviewers))
        if self._stores.reviewers is not None:
            self._stores.reviewers.set(project.id, repo_name, logins)
        return self.reviewers(name, repo_name)

    def labels(self, name: str, repo_name: str) -> Labels:
        project = self._get(name)
        self._repos.get(project, repo_name)
        found = [] if self._stores.labels is None else self._stores.labels.get(project.id, repo_name)
        return Labels(labels=found)

    def set_labels(self, name: str, repo_name: str, body: LabelsBody) -> Labels:
        """The labels put on every MR/PR Limo opens in this repo (trimmed, duplicates dropped)."""
        project = self._get(name)
        self._repos.get(project, repo_name)
        labels = list(dict.fromkeys(label.strip() for label in body.labels if label.strip()))
        if self._stores.labels is not None:
            self._stores.labels.set(project.id, repo_name, labels)
        return self.labels(name, repo_name)

    def auto_merge(self, name: str, repo_name: str) -> AutoMerge:
        project = self._get(name)
        self._repos.get(project, repo_name)
        store = self._stores.auto_merge
        return AutoMerge(auto_merge=store is not None and store.get(project.id, repo_name))

    def set_auto_merge(self, name: str, repo_name: str, body: AutoMergeBody) -> AutoMerge:
        """Open this repo's MRs/PRs with auto-merge on (open ones get it on their next check) or not."""
        project = self._get(name)
        self._repos.get(project, repo_name)
        if self._stores.auto_merge is not None:
            self._stores.auto_merge.set(project.id, repo_name, body.auto_merge)
        return self.auto_merge(name, repo_name)

    def remove(self, name: str) -> None:
        with self._lock:
            project = self._idle(name)
            self._stores.projects.delete(project.id)
            shutil.rmtree(self._paths.tickets_dir / project.name, ignore_errors=True)
            shutil.rmtree(self._paths.repos_dir / project.name, ignore_errors=True)
            if self._paths.architecture_dir is not None:
                shutil.rmtree(self._paths.architecture_dir / project.id, ignore_errors=True)
            shutil.rmtree(project.workspace, ignore_errors=True)

    def _get(self, name: str) -> Project:
        project = self._stores.projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _idle(self, name: str) -> Project:
        project = self._get(name)
        if any(project_id == project.id for _, project_id, _ in self._stores.runs.active_runs()):
            raise Conflict("project_busy", f"an agent is running on {name}; try again when it ends")
        return project

    def _in_use(self, project: Project, repo: Repo) -> bool:
        """A ticket worktree of the project was made from this repo (its `.git` file points into it)."""
        tickets = self._paths.tickets_dir / project.name
        marker = str(Path(repo.workspace) / ".git")
        return any(
            marker in (t / ".git").read_text(errors="ignore")
            for t in (tickets.iterdir() if tickets.is_dir() else [])
            if (t / ".git").is_file()
        )

    def _clean(self, workspace: Path) -> None:
        if self._git.changed_tracked(workspace):
            raise Conflict("workspace_dirty", "the workspace has uncommitted changes")

    def _check_git(self, repo: Repo) -> ConnectionCheck:
        try:
            found = self._git.remote_has_branch(Path(repo.workspace), repo.default_branch)
        except GitError:
            return ConnectionCheck(name="git", ok=False, detail="git could not reach origin")
        detail = "origin answers" if found else f"origin has no branch {repo.default_branch}"
        return ConnectionCheck(name="git", ok=found, detail=detail)

    def _check_host(self, git_url: str, host: str) -> list[ConnectionCheck]:
        try:
            access = self._host.repo_access(HostProject("check", git_url, host))
        except HostError as e:
            return [
                ConnectionCheck(name="host", ok=False, detail=str(e)),
                ConnectionCheck(name="push", ok=False, detail="unknown until the host API answers"),
            ]
        push = "the token may push and open merge requests" if access.can_push else "the token is read-only"
        return [
            ConnectionCheck(name="host", ok=True, detail=f"{host} API sees the repo"),
            ConnectionCheck(name="push", ok=access.can_push, detail=push),
        ]
