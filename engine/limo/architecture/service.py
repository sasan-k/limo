"""The Architecture page: start an architecture run in its own worktree on the repo's open architecture
branch, push its `context/` changes there (never to the default branch), open that branch's MR from the page,
and read the snapshot and its git history from the branch (the default branch when none is open)."""

import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from limo.agents.architecture_context import REVISE_SCOPE, run_mode, run_repo, run_upto
from limo.agents.models import NOTE_LIMIT, Run, RunIn
from limo.agents.service import RunService
from limo.architecture.models import (
    ArchitectureOverview,
    ArchitectureRunIn,
    ContextDiff,
    ContextDoc,
    ContextFile,
    ContextGroup,
    ContextVersion,
)
from limo.artifacts.answer import describe, parse_answer
from limo.artifacts.models import ReviewNote, review_of
from limo.artifacts.repo import ArtifactBranch, ArtifactBranchRepo
from limo.artifacts.service import ArtifactReviews
from limo.common.errors import Conflict, ExternalError, NotFound, Unprocessable
from limo.projects.models import Project, Repo
from limo.projects.repo import ProjectRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.requirements.models import SpecRun
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import DEPENDENCY_DIRS, architecture_workspace, link_dependencies

CONTEXT = "context"
RULES = ("code-rules.md", "security.md", "performance.md")
ADR_STATUS = re.compile(r"^status: ([a-z]+)", re.M)
ADR_FILE = re.compile(r"^adr/ADR-(\d+)\.md$")
RUNS_SHOWN = 5
HISTORY_LIMIT = 50
SUBJECT = "architecture"
REPLY_LIMIT = 4000  # chars of a revise run's answer posted on the MR

log = logging.getLogger(__name__)


def _group(name: str) -> ContextGroup:
    if name.startswith("adr/"):
        return "decisions"
    if name == "questions.md":
        return "questions"
    return "rules" if name in RULES else "snapshot"


def architecture_branch(n: int) -> str:
    return f"limo/architecture-{n}"


def _order(name: str) -> tuple[int, int, str]:
    groups = ("snapshot", "rules", "decisions", "questions")
    adr = ADR_FILE.match(name)
    first = name in ("INDEX.md", "adr/INDEX.md")
    return groups.index(_group(name)), 0 if first else int(adr.group(1)) if adr else 1, name


@dataclass(frozen=True)
class ArchitectureStores:
    repos: ProjectRepos
    branches: ArtifactBranchRepo
    reviews: ArtifactReviews
    root: Path  # architecture worktrees: <root>/<project>/<repo>


class ArchitectureService:
    def __init__(
        self,
        projects: ProjectRepo,
        runs: RunService,
        git: GitOps,
        workspace_lock: threading.RLock,
        stores: ArchitectureStores,
    ) -> None:
        self._projects = projects
        self._repos = stores.repos
        self._runs = runs
        self._git = git
        self._lock = workspace_lock
        self._branches = stores.branches
        self._reviews = stores.reviews
        self._root = stores.root
        runs.after_success("architecture", self._publish)

    # ---------- the three buttons ----------
    def start(self, project_name: str, data: ArchitectureRunIn, repo: str | None = None) -> Run:
        project, found = self._project(project_name, repo)
        note = (data.stack or "").strip() or None
        with self._lock:
            blocked = self._blocked(project, found)
            if blocked is not None:
                raise Conflict("architecture_blocked", blocked)
            args = data.mode if project.name == project_name else f"{data.mode} repo={project.name}"
            if data.mode == "revise":
                note, upto = self._feedback(project, found, data.feedback)
                args += f" upto={upto}" if upto else ""
            try:
                self._prepare(project, found)
            except GitError as e:
                raise ExternalError("git_failed", f"could not prepare the architecture branch: {e}") from e
            return self._runs.start(project_name, RunIn(agent="architecture", args=args, note=note))

    def _feedback(self, project: Project, repo: Repo, typed: str | None) -> tuple[str, str | None]:
        """Apply feedback: the MR comments not applied yet plus what was typed on the page, as the run's
        task; and the newest comment it takes."""
        record = self._current(project, repo)
        if record is None or record.pushed_at is None:
            raise Conflict("nothing_to_revise", "no pushed architecture branch to revise")
        comments = self._reviews.feedback(repo, record)
        typed = (typed or "").strip()
        if not comments and not typed:
            raise Unprocessable("no_feedback", "no new MR comments and no feedback typed")
        items = [(f"MR comment {c.id}", c.body) for c in comments]
        items += [("from the Architecture page", typed)] if typed else []
        lines = ["review feedback to apply:"]
        for source, body in items:
            text = "\n  ".join(body.strip().splitlines())
            lines.append(f"- [{source}] {text}")
        note = "\n".join(lines)
        if len(note) > NOTE_LIMIT:
            cut = "\n… (feedback cut here: too long for one run; apply the rest next)"
            note = note[: NOTE_LIMIT - len(cut)] + cut
        return note, comments[-1].id if comments else None

    def _prepare(self, project: Project, repo: Repo) -> None:
        """The worktree on the open architecture branch (a new branch from the default one when none is open),
        up to date with the default branch when that merges cleanly, with no leftovers of a failed run.
        Context commits an older Limo left unpushed on the default branch move to the new branch."""
        workspace = Path(project.workspace)
        self._git.fetch(workspace)
        record = self._current(project, repo) or self._branches.add(
            project.id, repo.name, SUBJECT, architecture_branch(self._next(project, repo))
        )
        path = self._path(project, repo)
        if path.is_dir() and self._git.current_branch(path) != record.branch:
            self._git.remove_worktree(workspace, path)
        if not path.is_dir():
            path.parent.mkdir(parents=True, exist_ok=True)
            self._git.add_worktree(workspace, path, record.branch, project.default_branch)
            if self._git.current_branch(workspace) == project.default_branch:
                self._git.move_unpushed(workspace, project.default_branch, path)
        else:
            self._git.reset_workspace(path, DEPENDENCY_DIRS)
            if self._git.behind(path, project.default_branch):
                self._git.merge_clean(path, project.default_branch)
        link_dependencies(workspace, path)

    def push(self, project_name: str, repo: str | None = None) -> ArchitectureOverview:
        """Push again: context commits that a failed push left on the architecture branch."""
        project, found = self._project(project_name, repo)
        with self._lock:
            if self._runs.active_count() > 0:
                raise Conflict("architecture_blocked", "a run is in progress")
            record = self._current(project, found)
            if record is None or not self._path(project, found).is_dir():
                raise Conflict("nothing_to_push", "no architecture branch to push")
            error = self._push(project, found, record)
            if error is not None:
                raise ExternalError("git_failed", error)
        return self.overview(project_name, repo)

    def open_mr(self, project_name: str, repo: str | None = None) -> ArchitectureOverview:
        """The Create MR button: the open architecture branch's MR/PR into the default branch."""
        project, found = self._project(project_name, repo)
        with self._lock:
            record = self._current(project, found)
            if record is None:
                raise Conflict("nothing_to_review", "no architecture branch yet; run architecture first")
            if self._unpushed(project, found, record) > 0:
                raise Conflict("branch_not_pushed", "context changes are not pushed yet; push them first")
            self._reviews.open_mr(found, record, f"Architecture: context snapshot of {found.name}")
        return self.overview(project_name, repo)

    def _publish(self, run: Run) -> str | None:
        """After a successful run: commit `context/` on the architecture branch and push it (no MR yet)."""
        if self._projects.get_by_name(run.project) is None:
            return f"project not found: {run.project}"
        project, found = self._project(run.project, run_repo(run.args))
        with self._lock:  # the runner must not switch branches mid-publish
            record = self._current(project, found)
            path = self._path(project, found)
            if record is None or not path.is_dir():
                return "no architecture branch to publish to"
            mode = run_mode(run.args)
            message = "architecture: review fixes" if mode == "revise" else f"architecture: {mode}"
            try:
                changed = self._commit(path, mode, message)
            except GitError as e:
                return f"commit failed: {e}"
            finally:
                self._reset(path, project.name)
            error = self._push(project, found, record) if self._unpushed(project, found, record) else None
            if mode == "revise":
                self._answer(found, record, run, changed and error is None)
            return error

    def _commit(self, path: Path, mode: str, message: str) -> bool:
        """init/refresh: context/ only; revise: also ADRs and agent docs a review asked for, never code."""
        if mode != "revise":
            return self._git.commit_dir(path, CONTEXT, message)
        files = [f for f in self._git.changed_files(path) if REVISE_SCOPE.can_write(f)]
        return self._git.commit_files(path, files, message)

    def _answer(self, repo: Repo, record: ArtifactBranch, run: Run, pushed: bool) -> None:
        """A revise run's feedback is handled: its comments stop showing; the MR gets the run's answer and its
        settings; what only the human can do goes to the page and the Inbox, never to the reviewer."""
        upto = run_upto(run.args)
        authors = self._reviews.authors_upto(repo, record, upto)
        if upto is not None:
            self._reviews.handled(record, upto)
        parsed = parse_answer(run.output or "")
        todos = list(parsed.needs_you)
        if parsed.changes is not None and (refused := self._reviews.update_mr(repo, record, parsed.changes)):
            todos.append(f"Set on the MR by hand ({refused}): {describe(parsed.changes)}")
        self._reviews.leave_todos(record, todos)
        head = f"Pushed review fixes to `{record.branch}`." if pushed else "No change was pushed."
        answer = parsed.reply[:REPLY_LIMIT]
        asked = self._reviews.ask_review(repo, record, authors)
        mentions = " ".join(f"@{u}" for u in asked)
        ask = f"{mentions} please review again and approve." if asked else "Please review again and approve."
        self._reviews.reply(repo, record, "\n\n".join(part for part in (head, answer, ask) if part))

    def _push(self, project: Project, repo: Repo, record: ArtifactBranch) -> str | None:
        try:
            self._git.push_latest(self._path(project, repo), record.branch)
        except GitError as e:
            self._branches.set_pushed(record.id, str(e))
            return f"push failed: {e}"
        self._branches.set_pushed(record.id, None)
        return None

    def _reset(self, path: Path, name: str) -> None:
        try:
            self._git.reset_workspace(path, DEPENDENCY_DIRS)  # nothing but context/ leaves a run
        except GitError as e:
            log.warning("architecture worktree reset failed for %s: %s", name, e)

    # ---------- reading ----------
    def overview(self, project_name: str, repo: str | None = None) -> ArchitectureOverview:
        project, found = self._project(project_name, repo)
        workspace = Path(project.workspace)
        with self._lock:
            try:
                self._git.fetch(workspace)
            except GitError as e:
                log.warning("fetch failed for %s: %s", project.name, e)
            record = self._current(project, found)
            ref = self._ref(project, record)
            blocked = self._blocked(project, found)
            unpushed = 0 if record is None else self._unpushed(project, found, record)
            comments = [] if record is None else self._reviews.feedback(found, record)
            todos = [] if record is None else self._reviews.todos(record)
        mine = repo if project.name != project_name else None
        recent = self._runs.runs_for_agent(project.id, "architecture", RUNS_SHOWN * 4)
        runs = [
            SpecRun(run=run, calls=self._runs.tool_calls(run.id))
            for run in [r for r in recent if run_repo(r.args) == mine][:RUNS_SHOWN]
        ]
        return ArchitectureOverview(
            branch=ref.removeprefix("origin/"),
            base=project.default_branch,
            files=self._files(project, ref),
            runs=runs,
            blocked=blocked,
            unpushed=unpushed,
            review=review_of(record),
            feedback=[ReviewNote(id=c.id, body=c.body) for c in comments],
            todos=[ReviewNote(id=t.id, body=t.body) for t in todos],
        )

    def file(self, project_name: str, path: str, repo: str | None = None) -> ContextDoc:
        project, found = self._project(project_name, repo)
        ref = self._ref(project, self._current(project, found, refresh=False))
        content = self._git.show_file(Path(project.workspace), ref, path)
        if content is None:
            raise NotFound("file_not_found", f"{path} is not on {ref.removeprefix('origin/')}")
        return ContextDoc(path=path, content=content)

    def history(self, project_name: str, path: str, repo: str | None = None) -> list[ContextVersion]:
        project, found = self._project(project_name, repo)
        ref = self._ref(project, self._current(project, found, refresh=False))
        try:
            versions = self._git.file_versions(Path(project.workspace), path, HISTORY_LIMIT, ref)
        except GitError as e:
            raise ExternalError("git_failed", "history unavailable") from e
        return [ContextVersion(version=v.version, saved_at=v.saved_at, message=v.message) for v in versions]

    def diff(self, project_name: str, path: str, version: str, repo: str | None = None) -> ContextDiff:
        project, _ = self._project(project_name, repo)
        try:
            diff = self._git.file_diff(Path(project.workspace), version, path)
        except GitError as e:
            raise NotFound("version_not_found", f"version {version} not found") from e
        return ContextDiff(version=version, diff=diff)

    # ---------- helpers ----------
    def _files(self, project: Project, ref: str) -> list[ContextFile]:
        workspace = Path(project.workspace)
        try:
            paths = self._git.tree_files(workspace, ref, f"{CONTEXT}/")
        except GitError:
            return []
        names = sorted((p.removeprefix(f"{CONTEXT}/") for p in paths if p.endswith(".md")), key=_order)
        files: list[ContextFile] = []
        for name in names:
            status = None
            if ADR_FILE.match(name):
                text = self._git.show_file(workspace, ref, f"{CONTEXT}/{name}") or ""
                found = ADR_STATUS.search(text)
                status = found.group(1) if found else None
            files.append(ContextFile(path=f"{CONTEXT}/{name}", group=_group(name), status=status))
        return files

    def _blocked(self, project: Project, repo: Repo) -> str | None:
        """Why no architecture run can start now, or None."""
        if self._runs.active_count() > 0:
            return "a run is in progress"
        record = self._current(project, repo, refresh=False)
        if record is not None and self._unpushed(project, repo, record) > 0:
            return "context changes are not pushed yet; push them first"
        return None

    def _current(self, project: Project, repo: Repo, refresh: bool = True) -> ArtifactBranch | None:
        """The repo's open architecture branch (its MR state read back first), or None."""
        record = self._branches.latest(project.id, repo.name, SUBJECT)
        if record is not None and refresh:
            record = self._reviews.refresh(repo, record)
        return record if record is not None and record.state == "open" else None

    def _next(self, project: Project, repo: Repo) -> int:
        return self._branches.count(project.id, repo.name, SUBJECT) + 1

    def _unpushed(self, project: Project, repo: Repo, record: ArtifactBranch) -> int:
        path = self._path(project, repo)
        if not path.is_dir():
            return 0
        return self._git.unpushed(path, record.branch, project.default_branch)

    def _path(self, project: Project, repo: Repo) -> Path:
        return architecture_workspace(self._root, project.id, repo.name)

    def _ref(self, project: Project, record: ArtifactBranch | None) -> str:
        """The open architecture branch once pushed, else the default branch."""
        if record is not None and self._git.has_origin_branch(Path(project.workspace), record.branch):
            return f"origin/{record.branch}"
        return f"origin/{project.default_branch}"

    def _project(self, name: str, repo: str | None = None) -> tuple[Project, Repo]:
        """The project, or with `repo` the project as seen from that repo: its name, URL, workspace and
        default branch (same id, so runs stay the project's); and that repo."""
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        if repo is None or repo == project.name:
            return project, project.repo()
        found = self._repos.get(project, repo)
        fields = ("name", "git_url", "host", "default_branch", "workspace")
        return project.model_copy(update={f: getattr(found, f) for f in fields}), found
