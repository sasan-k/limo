import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from limo.artifacts.todos import ReviewTodoRepo, TodoSubject
from limo.board.moves import MoveRepo
from limo.common.errors import Conflict, ExternalError
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.ports import (
    LIMO_MARK,
    HostError,
    HostProject,
    MrChanges,
    MrStatus,
    RepoHost,
    ReviewComment,
    new_since,
)
from limo.hosts.repo import MergeRequestRepo, MrRecord, NewMr
from limo.hosts.repo_url import parse_repo
from limo.projects.models import Project
from limo.projects.reviewers import AutoMergeRepo, LabelRepo, ReviewerRepo
from limo.requirements.paths import reports_dir
from limo.runner.models import PollResult
from limo.runner.mr_text import mr_description, mr_title
from limo.runner.tickets import TicketBoard, TicketRef
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import LINKED, TicketWorkspaces

log = logging.getLogger(__name__)


FINISHED = ("done", "abandoned")
REVIEW_AUTHOR = re.compile(r"^- @([\w.-]+): ", re.M)


def _write_review(workspace: Path, ticket: str, comments: list[ReviewComment], carried: str = "") -> None:
    """`work/reports/TKT-n-review-<k>.md`: one `- @author: body` line per new MR comment, after `carried`
    (the lines of a review whose fix was not pushed yet: the next fix pass answers both). A person's
    comment (it has an id: on the host, or typed in Limo) always gets an `@` line, `@reviewer` when its
    author is unknown; only the engine's own findings (no id) are bare `- body` lines."""
    reports = reports_dir(workspace)
    reports.mkdir(parents=True, exist_ok=True)
    k = len(list(reports.glob(f"{ticket}-review-*.md"))) + 1
    lines = "".join(f"- @{_who(c)}: {c.body}\n" if _who(c) else f"- {c.body}\n" for c in comments)
    (reports / f"{ticket}-review-{k}.md").write_text(carried + lines)


def _who(comment: ReviewComment) -> str:
    """The `@` handle of a comment's line in a review report; '' for the engine's own finding."""
    return comment.author or ("reviewer" if comment.id else "")


def latest_review(workspace: Path, ticket: str) -> tuple[int, str] | None:
    """The newest review report of the ticket: (k, its text)."""
    reports = reports_dir(workspace)
    found = (
        sorted(
            (int(p.stem.rsplit("-", 1)[1]), p)
            for p in reports.glob(f"{ticket}-review-*.md")
            if p.stem[-1].isdigit()
        )
        if reports.is_dir()
        else []
    )
    if not found:
        return None
    k, path = found[-1]
    return k, path.read_text()


def _bodies(comments: list[ReviewComment]) -> str:
    """What `merge_requests.seen` records: each comment's id and a hash of its body."""
    return json.dumps({c.id: hashlib.sha256(c.body.encode()).hexdigest()[:16] for c in comments})


def _edited(comments: list[ReviewComment], seen: str, new: list[ReviewComment]) -> list[ReviewComment]:
    """Comments read before whose body changed since (not the new ones); none until `seen` is recorded."""
    if not seen:
        return []
    before: dict[str, str] = json.loads(seen)
    now: dict[str, str] = json.loads(_bodies(comments))
    fresh = {c.id for c in new}
    return [c for c in comments if c.id not in fresh and before.get(c.id, now[c.id]) != now[c.id]]


NO_ACTION = re.compile(
    r"(still working|working on (it|this|an earlier)|in progress|\bon it\b|investigating"
    r"|(will|'ll) replace this comment"
    r"|(will|'ll) (review|take a look|look)|^(re)?viewing\b|queued|review (started|requested)"
    r"|started (a |the )?review|^(lgtm|looks good( to me)?|approved?"
    r"|no (further )?(issues|comments|changes)( found| needed| requested)?)\W*$)",
    re.I,
)


def _record(result: PollResult, ticket: str, outcome: str) -> None:
    """Put one MR check's outcome in the poll result."""
    if outcome == "capped":
        result.capped.append(ticket)
    elif outcome == "held":
        return
    elif outcome == "merged":
        result.merged.append(ticket)
    elif outcome:
        result.changes_requested.append(ticket)
    if outcome == "commented":
        result.commented.append(ticket)
    if outcome in ("commented", "pipeline"):  # not a conflict: always code, straight to Build
        result.triage.append(ticket)


CI_FILES = (".gitlab-ci.yml", ".github/workflows")


def has_ci(repo: Path) -> bool:
    """The repo runs a pipeline on its MRs (a GitLab CI file or GitHub workflows)."""
    return any((repo / name).exists() for name in CI_FILES)


def no_action(body: str) -> bool:
    """A reviewer's status or approval reply with nothing to fix ("still working on an earlier request",
    "LGTM"): short, one paragraph, no code. It must not start a fix pass that changes nothing."""
    text = body.strip()
    return len(text) <= 200 and "\n\n" not in text and "`" not in text and NO_ACTION.search(text) is not None


ANSWERS_SHOWN = 6000  # characters of a fix pass's answers quoted in the re-review ask


# A reviewer bot may decide approval with a word filter: it finds "approve" and treats the comment as "do not
# approve" when a negating word (not, no, avoid …) sits in the ~80 characters before it (Proxima, TKT-46).
# So "approve" is only ever asked for in a sentence with nothing negating before it, at the end, and the word
# never appears inside the quoted answers.
APPROVE_LAST = (
    "Request changes for an item that is still open, or for a new issue that blocks merging (a security or"
    " correctness problem, an unmet scenario).\n\n"
    "Once every item above checks out and the pipeline is green, please review and approve."
)
_APPROVE_WORD = re.compile(r"\bapprove\b", re.IGNORECASE)


def _quoted(answers: str) -> str:
    """A fix pass's answers as quoted in an ask: cut short, the word "approve" put as "sign off"."""
    shown = answers if len(answers) <= ANSWERS_SHOWN else answers[:ANSWERS_SHOWN].rstrip() + "\n…"
    return _APPROVE_WORD.sub("sign off", shown.strip())


def _ask_again(asked: list[str], answers: str, changed: bool = True) -> str:
    """The re-review ask after a fix pass: its answer to each comment, and to check those items only. A
    fresh full review each round found new things every time: rounds without end."""
    names = " ".join(f"@{u}" for u in asked)
    head = f"{names} please review again." if names else "Please review again."
    if not answers.strip():
        return f"{head} The agent pushed fixes for your comments: check they are addressed.\n\n{APPROVE_LAST}"
    what = "" if changed else " It changed no code this round."
    return (
        f"{head}{what} The agent answered each comment below (✅ done, with proof · ❓ a question for you)."
        f" Check these items only.\n\n{_quoted(answers)}\n\n{APPROVE_LAST}"
    )


_ANSWERS = re.compile(r"-build-review-(\d+)\.md$")
_QUESTION = re.compile(r"❓\s*(.+?)(?=(?:✅|❓)|\n\s*\n|\Z)", re.DOTALL)
QUESTION_MAX = 600


_ENGINE_HANDLES = re.compile(r"engine handles", re.IGNORECASE)


def questions(answers: str) -> list[str]:
    """A fix pass's ❓ items for a person: what it could not do or decide. Not the ones it marks "the engine
    handles this" (commit, push, MR edits, a re-review request): Limo does those itself."""
    found = (" ".join(m.group(1).split()) for m in _QUESTION.finditer(answers))
    return [
        q if len(q) <= QUESTION_MAX else q[: QUESTION_MAX - 1].rstrip() + "…"
        for q in found
        if q and not _ENGINE_HANDLES.search(q)
    ]


@dataclass(frozen=True)
class _PollPass:
    """One poll's running state: ticket statuses as moved so far, tickets whose fix pass ran, the result."""

    statuses: dict[str, str]
    tried: frozenset[str]
    result: PollResult


def _edits(paths: list[str]) -> list[str]:
    """Uncommitted paths that are a fix's work, not the dependency links every worktree has."""
    return [p for p in paths if p.rstrip("/") not in LINKED]


def fix_answers(workspace: Path, ticket: str, after: int = 0) -> tuple[int, str] | None:
    """The newest fix pass's answers not posted yet: (k, `TKT-n-build-review-<k>.md`) with the highest k
    above `after`. Not only the newest review's: a reviewer bot editing its comment between the fix pass and
    the push opens a newer review round, and the answers must still go out."""
    folder = reports_dir(workspace)
    found = (
        sorted(
            (int(m.group(1)), p)
            for p in folder.glob(f"{ticket}-build-review-*.md")
            if (m := _ANSWERS.search(p.name))
        )
        if folder.is_dir()
        else []
    )
    for k, path in reversed(found):
        text = path.read_text().strip() if k > after else ""
        if text:
            return k, text
    return None


def _ask_after_catch_up(asked: list[str]) -> str:
    """After Limo merged the latest default branch into an approved MR: approve again (no other change)."""
    names = " ".join(f"@{u}" for u in asked)
    head = f"{names} please approve again." if names else "Please approve again."
    return (
        f"{head} Limo merged the latest default branch into this branch so it can merge; nothing else"
        " changed."
    )


def _ask(asked: list[str], ticket: str) -> str:
    """The review request: only what the reviewer must check before approving."""
    names = " ".join(f"@{u}" for u in asked)
    ask = f"{names} please review and approve." if names else "Please review and approve."
    return (
        f"{ask} Check that this change:\n"
        "- introduces no security issue;\n"
        "- introduces no performance issue;\n"
        f"- changes no existing test of other behaviour, and a functional or spec test only where {ticket}'s"
        " requirements directly require it;\n"
        f"- has functional tests for every scenario, edge case and production failure of {ticket}: list each"
        " gap.\n"
        "Request changes otherwise."
    )


class PollFailed(ExternalError):
    """A host call failed for one MR or more; `result` holds what the others' checks found."""

    def __init__(self, result: PollResult) -> None:
        super().__init__("host_error", "repo host call failed")
        self.result = result


class ReviewRounds(Protocol):
    def review_rounds(self, project_id: str, ticket: str) -> tuple[int, bool]:
        """(review-round escalations of the ticket so far, whether one is still open)."""
        ...

    def decision_pending(self, project_id: str, ticket: str) -> bool:
        """The resolver is deciding about the ticket, or decided and its stage run has not started yet."""
        ...


@dataclass(frozen=True)
class ShipStores:
    mrs: MergeRequestRepo
    reviewers: ReviewerRepo
    issues: IssueRepo
    labels: LabelRepo | None = None
    auto_merge: AutoMergeRepo | None = None  # repos whose MRs open with auto-merge on
    rounds: ReviewRounds | None = None  # escalations of too many review rounds
    round_limit: int = 0  # review rounds before a person decides (0: no limit)
    after_pipeline: bool = False  # ask reviewers only once the MR's pipeline passed (repos with CI)
    todos: ReviewTodoRepo | None = None  # a fix pass's ❓ items wait in the Inbox as to-dos of the ticket
    moves: MoveRepo | None = None  # ticket moves: the engine undoes only its own parks, never a decision


# Hands a fix pass's ❓ items to the resolver before any person (IncidentService.questions): True when it
# took them; False leaves them as Inbox to-dos.
RouteQuestions = Callable[[Project, str, list[str]], bool]
# Hands a stalled MR to the resolver (IncidentService.stalled): its merge log, and whether a person decides
# now (the resolver had its tries on this state); True when an incident opened.
RouteStall = Callable[[Project, str, list[str], bool], tuple[bool, str]]  # (handed, why not / what)
StallBlock = Callable[[Project, str], str]  # why no hand-over can happen now ('': it can)
STALL_CHECKS = 2  # checks in a row with nothing new before the resolver looks
STALL_TRIES = 3  # resolver tries on the same stuck state before a person
STALL_LOG = 40  # merge-log lines in the resolver's bundle


# The ticket has work QA or Docs is not done with (CheckService.holds)
HoldPush = Callable[[Project, str], bool]


class ShippingService:
    def __init__(
        self,
        git: GitOps,
        host: RepoHost,
        stores: ShipStores,
        board: TicketBoard,
        worktrees: TicketWorkspaces,
    ) -> None:
        self._git = git
        self._rounds = stores.rounds
        self._moves = stores.moves
        self._round_limit = stores.round_limit
        self._after_pipeline = stores.after_pipeline
        self._todos = stores.todos
        self._route_stall: RouteStall | None = None
        self._stall_block: StallBlock | None = None
        self._worktrees = worktrees
        self._host = host
        self._mrs = stores.mrs
        self._reviewers = stores.reviewers
        self._issues = stores.issues
        self._labels = stores.labels
        self._auto_merge_repos = stores.auto_merge
        self._board = board
        self._route_questions: RouteQuestions | None = None
        self._held: HoldPush = lambda _project, _ticket: False

    def route_stall(self, route: RouteStall, block: StallBlock | None = None) -> None:
        self._route_stall = route
        self._stall_block = block

    def route_questions(self, route: RouteQuestions) -> None:
        """A fix pass's ❓ items go to the resolver first (set once the incident service exists)."""
        self._route_questions = route

    def hold_push(self, held: HoldPush) -> None:
        """Work QA has not passed yet is not pushed by the MR checks (set once the check service exists)."""
        self._held = held

    def commit_work(self, project: Project, ticket: str) -> bool:
        """Commit the ticket's work on its branch, nothing pushed. False: a build left conflict markers, so
        the ticket went back to Build."""
        try:
            workspace = self._worktrees.ensure(project, ticket)
            left = self._git.has_markers(workspace, self._git.changed_tracked(workspace))
            if left:  # it runs again, nothing is pushed
                where = TicketRef(Path(project.workspace), project.name, ticket)
                reason = f"Conflict markers left in {', '.join(left)}: Build resolves them"
                self._board.set_status(where, "planned", reason)
                return False
            self._git.commit_all(workspace, self._title(project, ticket), LINKED)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
        return True

    def needs_ship(self, project_id: str, ticket: str) -> bool:
        mr = self._mrs.open_for_ticket(project_id, ticket)
        return mr is None or mr.needs_push

    def mark_push(self, project_id: str, ticket: str) -> None:
        """The ticket's open MR gets the worktree's work on the next ship."""
        mr = self._mrs.open_for_ticket(project_id, ticket)
        if mr is not None:
            self._mrs.set_needs_push(mr.id, True)

    def has_local_work(self, project: Project, ticket: str) -> bool:
        """The ticket's worktree holds edits or commits that are on no MR yet."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        workspace = self._worktrees.path(project, ticket)
        if mr is None or not workspace.is_dir():
            return False
        try:
            edits = _edits(self._git.dirty_paths(workspace))
            return bool(edits) or self._git.ahead(workspace, mr.branch) > 0
        except GitError:
            return False

    def merged_mr(self, project_id: str, ticket: str) -> MrRecord | None:
        """The ticket's latest MR when it is merged (none open): the ticket is done for good."""
        latest = self._mrs.latest_by_ticket(project_id).get(ticket)
        return latest if latest is not None and latest.state == "merged" else None

    def ship_followup(self, project: Project, ticket: str, merged: MrRecord) -> int | None:
        """A run that went on after the ticket's MR was merged (a fix pass the merge overtook): its changes
        go out as a follow-up MR from a branch of their own, so nothing it did is lost; reviewed and merged
        like any MR. Returns its number; None when nothing differs from the default branch after the merge."""
        try:
            workspace = self._worktrees.ensure(project, ticket)
            base = self._worktrees.repo(project, ticket).default_branch
            self._git.commit_all(workspace, self._title(project, ticket), LINKED)
            self._worktrees.catch_up(project, ticket)
            if not self._git.differs(workspace, base):
                return None
            branch = f"{self._worktrees.branch(project, ticket)}-followup-{merged.number}"
            self._git.push_as(workspace, branch)
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
        host_project, _ = self._host_project(project, ticket)
        title = f"{self._title(project, ticket)} (follow-up of !{merged.number})"
        text = (
            f"Follow-up of !{merged.number} ({ticket}), which was merged while Build was still fixing its"
            " review comments. This MR holds those fixes, so they are not lost."
        )
        try:
            ref = self._host.find_merge_request(host_project, branch)
            if ref is None:
                ref = self._host.open_merge_request(host_project, branch, base, title)
            self._host.update_merge_request(
                host_project, ref.number, MrChanges(description=text, title=title)
            )
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.add(NewMr(project.id, ticket, branch), ref)
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is not None:
            self._mrs.log(mr.id, f"Follow-up of !{merged.number}: the fixes made after it was merged")
            self._ask(project, mr)
            self._open_auto_merge(project, mr, False)
        return ref.number

    def fix_due(self, project_id: str) -> frozenset[str]:
        """Tickets whose open MR got review comments a Build fix pass has not pushed yet."""
        return frozenset(m.ticket for m in self._mrs.open_for(project_id) if m.needs_push)

    def add_review(self, project: Project, ticket: str, text: str) -> None:
        """Feedback typed in Limo for a ticket with an open MR (in review, or back in Build after a fix pass
        stopped): a review report like the MR's comments, and the ticket to Build for a fix pass on the same
        MR. The caller checks no run of the ticket is under way."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None:
            raise Conflict("no_open_mr", f"{ticket} has no open MR/PR")
        workspace = Path(project.workspace)
        found = [ReviewComment("limo", text, "")]
        conflict = self._conflict_note(project, ticket)
        if conflict:  # the engine's own finding goes with the typed feedback
            found.append(ReviewComment("", conflict))
        pending = latest_review(workspace, ticket) if mr.needs_push else None  # asks not pushed yet
        _write_review(workspace, ticket, found, pending[1] if pending else "")
        reason = "Review feedback typed in Limo: a Build fix pass is due"
        self._board.set_status(TicketRef(workspace, project.name, ticket), "planned", reason)
        self._mrs.set_needs_push(mr.id, True)

    def queue_review(self, project: Project, ticket: str, text: str) -> None:
        """Feedback typed in Limo while a run of the ticket is under way: held, and sent to Build by
        `deliver_queued` once that run ends. Conflict without an open MR."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None:
            raise Conflict("no_open_mr", f"{ticket} has no open MR/PR")
        self._mrs.queue_review(project.id, ticket, text)
        self._mrs.log(mr.id, "Review feedback typed in Limo: held until the run under way ends")

    def queued_reviews(self, project: Project, ticket: str) -> list[str]:
        return self._mrs.queued_reviews(project.id, ticket).get(ticket, [])

    def deliver_queued(self, project: Project, busy: frozenset[str] | set[str]) -> list[str]:
        """Held feedback of tickets with no run under way goes to Build, as if typed now (all of a ticket's
        notes in one review report); a ticket whose MR closed or merged meanwhile drops it.
        Returns the tickets sent."""
        sent: list[str] = []
        for ticket, texts in self._mrs.queued_reviews(project.id).items():
            if ticket in busy:
                continue
            self._mrs.clear_queued_reviews(project.id, ticket)
            try:
                self.add_review(project, ticket, "\n\n".join(texts))
            except Conflict:
                continue  # no open MR any more: nothing to fix on
            sent.append(ticket)
        return sent

    def reply(self, project: Project, ticket: str, body: str) -> None:
        """The resolver judged the newest feedback needs no code change: its answer goes on the MR, the
        reviewers (Settings, else the commenters) are asked to check it, and the ticket is back in review
        with no fix pass due. Conflict without an open MR waiting for a fix."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None:
            raise Conflict("no_open_mr", f"{ticket} has no open MR")
        workspace = Path(project.workspace)
        review = latest_review(workspace, ticket)
        authors = REVIEW_AUTHOR.findall(review[1]) if review else []
        users = self._reviewers.get(project.id, self._worktrees.repo(project, ticket).name) or list(
            dict.fromkeys(authors)
        )
        host_project, _ = self._host_project(project, ticket)
        try:
            asked = self._host.request_review(host_project, mr.number, users) if users else []
            names = " ".join(f"@{u}" for u in asked)
            answer = _APPROVE_WORD.sub("sign off", body.strip())  # approval is asked for last, plainly
            text = f"{names} {answer}\n\n{APPROVE_LAST}" if names else f"{answer}\n\n{APPROVE_LAST}"
            self._host.comment_merge_request(host_project, mr.number, f"{LIMO_MARK}\n{text}")
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.set_needs_push(mr.id, False)
        self._mrs.set_ask_pending(mr.id, "")
        self._mrs.log(mr.id, "The resolver answered the review on the MR (no code change) and asked again")
        reason = f"MR !{mr.number}: the resolver answered the review, no code change: back to review"
        self._board.set_status(TicketRef(workspace, project.name, ticket), "review", reason)

    def ask_approval(self, project: Project, ticket: str, mention: str | None = None) -> bool:
        """The reviewers judged the MR good but did not approve (a bot that approves only on a plain ask):
        a comment with nothing but "@reviewer review and approve", and the ticket back in review with no fix
        pass due. `mention`: the handle the reviewer said to use (a bot whose login is not its handle), else
        the repo's reviewers, else whoever commented. False without an open MR or anyone to ask."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None:
            return False
        if self.has_local_work(project, ticket):
            self._mrs.log(mr.id, "Approval not asked: the worktree has work that is on no MR yet")
            return False
        host_project, _ = self._host_project(project, ticket)
        try:
            status = self._host.merge_request_status(host_project, mr.number)
            if not self._post_approval_ask(project, host_project, mr, status, mention):
                return False
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.set_needs_push(mr.id, False)
        self._mrs.set_ask_pending(mr.id, "")
        workspace = Path(project.workspace)
        states, _ = self._board.read(workspace, project.name)
        if any(t.id == ticket and t.status != "review" for t in states):
            reason = f"MR !{mr.number}: the reviewers judged it good: asked them to approve, back to review"
            self._board.set_status(TicketRef(workspace, project.name, ticket), "review", reason)
        return True

    def _post_approval_ask(
        self,
        project: Project,
        host_project: HostProject,
        mr: MrRecord,
        status: MrStatus,
        mention: str | None = None,
    ) -> bool:
        if status.approved:
            return False
        users = (
            [mention]
            if mention
            else self._reviewers.get(project.id, self._worktrees.repo(project, mr.ticket).name)
            or list(dict.fromkeys(c.author for c in reversed(status.change_requests) if c.author))
        )
        if not users:
            return False
        names = " ".join(f"@{u}" for u in users)
        self._host.comment_merge_request(host_project, mr.number, f"{LIMO_MARK}\n{names} review and approve")
        self._mrs.set_nudged(mr.id, status.head_sha)
        who = ", ".join("@" + u for u in users)
        self._mrs.log(mr.id, f"Asked {who} to approve (the resolver): green, nothing to fix")
        return True

    def rerun_ci(self, project: Project, ticket: str) -> bool:
        """The resolver judged a red pipeline not the change's fault (a flaky or timed-out job): its failed
        jobs run again, the ticket held from builds meanwhile; green sends it back to review, red again to
        the fix pass. False when there is no failed pipeline to run again."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None or not mr.needs_push or not mr.checked_sha:
            return False
        host_project, _ = self._host_project(project, ticket)
        try:
            if not self._host.retry_pipeline(host_project, mr.number):
                return False
        except HostError as e:
            self._mrs.log(mr.id, f"The failed pipeline was not run again: {str(e)[:300]}")
            return False
        self._mrs.set_retried(mr.id, mr.checked_sha)
        self._mrs.log(
            mr.id, f"The resolver ran the failed jobs again on {mr.checked_sha[:8]} (not the change's fault)"
        )
        return True

    def review_fix(self, project: Project, ticket: str) -> tuple[int, str] | None:
        """The review comments a Build fix pass must answer: the newest review report, while the ticket's
        open MR waits for that fix to be pushed."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None or not mr.needs_push:
            return None
        return latest_review(Path(project.workspace), ticket)

    def _host_project(self, project: Project, ticket: str) -> tuple[HostProject, str]:
        """The ticket's repo on its host, and that repo's default branch (the MR/PR base)."""
        repo = self._worktrees.repo(project, ticket)
        return HostProject(project.name, repo.git_url, repo.host), repo.default_branch

    def host_view(self, project: Project, ticket: str, query: str) -> str:
        """The resolver's host_query: `mr` → host_snapshot; `comments` → every comment on the ticket's
        newest MR, oldest first."""
        if query == "mr":
            return "\n".join(self.host_snapshot(project, ticket))
        records = self._mrs.all_for_ticket(project.id, ticket)
        if not records:
            return "No MR/PR yet."
        host_project, _ = self._host_project(project, ticket)
        comments = self._host.merge_request_comments(host_project, records[-1].number)
        lines = [f"- {c.id} @{c.author or '?'}: {c.body[:2000]}" for c in comments[-60:]]
        return "\n".join(lines) or "No comments."

    def host_snapshot(self, project: Project, ticket: str) -> list[str]:
        """The ticket's newest MR as the code host shows it now (state, approval, pipeline and its failed
        jobs, auto-merge, change requests), as Markdown lines; read-only."""
        records = self._mrs.all_for_ticket(project.id, ticket)
        if not records:
            return ["No MR/PR yet."]
        mr = records[-1]
        try:
            host_project, base = self._host_project(project, ticket)
            st = self._host.merge_request_status(host_project, mr.number)
        except (HostError, ExternalError, GitError, OSError) as e:
            return [f"MR !{mr.number}: the host could not be read: {e}"]
        lines = [
            f"MR !{mr.number} {mr.url} (base {base})",
            f"- state: {st.state} · approved: {st.approved} · auto-merge on: {st.auto_merge}",
            f"- head: {st.head_sha or '-'} · pipeline: {st.ci}",
            f"- Limo's record: checked_sha {mr.checked_sha or '-'} · asked_sha {mr.asked_sha or '-'}"
            f" · needs_push {mr.needs_push} · ask_pending {mr.ask_pending or '-'}",
        ]
        lines += self._worktree_lines(project, mr)
        if st.ci_failed:
            lines += ["", "## Failed jobs (log tails)", *(f"````\n{job}\n````" for job in st.ci_failed)]
        if st.change_requests:
            lines += ["", "## Comments that ask for changes (newest last)"]
            lines += [f"- {c.id} @{c.author or '?'}: {c.body[:1500]}" for c in st.change_requests[-20:]]
        return lines

    def _worktree_lines(self, project: Project, mr: MrRecord) -> list[str]:
        """The ticket's worktree against the MR: edits not committed and commits not pushed are on no MR."""
        workspace = self._worktrees.path(project, mr.ticket)
        if not workspace.is_dir():
            return ["- worktree: none"]
        try:
            files = _edits(self._git.dirty_paths(workspace))
            ahead = self._git.ahead(workspace, mr.branch)
        except GitError as e:
            return [f"- worktree: could not be read: {str(e)[:200]}"]
        shown = ", ".join(files[:20]) + (f" and {len(files) - 20} more" if len(files) > 20 else "")
        return [
            f"- worktree: {len(files)} uncommitted file(s){': ' + shown if files else ''}"
            f" · {ahead} local commit(s) not pushed (neither is on the MR)"
        ]

    def ship(self, project: Project, ticket: str, waiting: bool = False) -> None:
        """Commit the ticket's branch, merge the latest default branch into it when that is clean (a conflict
        is found by poll and sent to a fix pass), push, and open its MR/PR on the ticket's repo or update it.
        The description is rewritten on every push and the reviewers are asked right away, pipeline or
        not. `waiting`: a depends_on ticket is not done yet, so auto-merge is turned on later."""
        branch = self._worktrees.branch(project, ticket)
        subject = self._title(project, ticket)
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if not self._push(project, ticket):
            return
        if mr is not None:
            self._mrs.log(mr.id, "Pushed the new commits")
            self._mrs.set_needs_push(mr.id, False)
            self._mrs.set_ask_pending(mr.id, "fix")
            if not self._taken_over(project, ticket, mr.number):
                self._describe(project, ticket, mr.number)
            self._ask_now(project, ticket)
            return
        host_project, base = self._host_project(project, ticket)
        try:
            ref = self._host.find_merge_request(host_project, branch)
            if ref is None:
                ref = self._host.open_merge_request(host_project, branch, base, subject)
                opened = True
            else:  # opened by an earlier ship that failed before recording it
                opened = False
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        self._mrs.add(NewMr(project.id, ticket, branch), ref)
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is not None:  # also for an MR an earlier, failed ship opened: its reviewers were never asked
            said = f"Opened !{ref.number}" if opened else f"Uses !{ref.number}, already open on the branch"
            self._mrs.log(mr.id, said)
            self._mrs.set_ask_pending(mr.id, "new")
        if self._taken_over(project, ticket, ref.number):
            self._announce(host_project, ticket, ref.number)
        else:
            self._describe(project, ticket, ref.number)
            if mr is not None:
                self._apply_rules(project, mr)
        self._ask_now(project, ticket)
        if opened and mr is not None:
            self._open_auto_merge(project, mr, waiting)

    def _taken_over(self, project: Project, ticket: str, number: int) -> bool:
        """The MR/PR was a human's, opened on the issue's branch before the ticket continued it: its title,
        description, assignee and labels stay theirs."""
        continued = self._worktrees.continued(project, ticket)
        return continued is not None and continued.pr == number

    def _announce(self, host_project: HostProject, ticket: str, number: int) -> None:
        """Say once on a taken-over MR/PR that the agent now pushes to it."""
        text = (
            f"{LIMO_MARK}\nThe agent continues this work as {ticket}: its commits go on top of this branch."
        )
        try:
            self._host.comment_merge_request(host_project, number, text)
        except HostError as e:
            log.warning("MR %s of %s: takeover not announced: %s", number, ticket, e)

    def _push(self, project: Project, ticket: str) -> bool:
        """Commit the ticket's code (the plan and stage reports stay in Limo's local work/ dir), merge
        origin's copy of its branch and the default branch, and push. False: nothing pushed, the ticket went
        back to Build (conflict markers a build left, or commits on origin's branch that conflict)."""
        try:
            if not self.commit_work(project, ticket):
                return False
            workspace = self._worktrees.path(project, ticket)
            files = self._worktrees.catch_up(project, ticket)
            if files and self._worktrees.behind_remote(project, ticket):
                self._hold_for_remote(project, ticket, files)
                return False
            self._git.push(workspace, self._worktrees.branch(project, ticket))
        except GitError as e:
            raise ExternalError("git_failed", "git command failed") from e
        return True

    def _hold_for_remote(self, project: Project, ticket: str, files: list[str]) -> None:
        """origin's copy of the branch has commits (pushed by someone else) that conflict with the local ones:
        never force-push over them; a Build fix pass merges them, resolves the conflicts and pushes again."""
        workspace = Path(project.workspace)
        branch = self._worktrees.branch(project, ticket)
        note = (
            f"origin/{branch} has commits this branch lacks that conflict with it in {', '.join(files)}:"
            f" merge origin/{branch}, keep both sides' intent, and resolve the conflicts."
        )
        mr = self._mrs.open_for_ticket(project.id, ticket)
        pending = latest_review(workspace, ticket) if mr is not None and mr.needs_push else None
        _write_review(workspace, ticket, [ReviewComment("", note)], pending[1] if pending else "")
        reason = f"origin/{branch} has new commits that conflict: Build merges them"
        self._board.set_status(TicketRef(workspace, project.name, ticket), "planned", reason)
        if mr is not None:
            self._mrs.set_needs_push(mr.id, True)

    def _closes(self, project: Project, ticket: str) -> str:
        """`Closes #N` for the ticket's issue (`Closes group/repo#N` when the issue lives in the project's
        repo and the MR in another one); '' without an issue."""
        row = self._issues.for_project(project.id).get(ticket)
        if row is None:
            return ""
        repo = self._worktrees.repo(project, ticket)
        try:
            home = parse_repo(project.git_url)
            same = parse_repo(repo.git_url) == home
        except HostError:
            home, same = "", repo.git_url == project.git_url
        prefix = "#" if same or not home else f"{home}#"
        closes = f"Closes {prefix}{row.number}"
        return f"{closes}\nPart of {prefix}{row.parent}" if row.parent else closes

    def _title(self, project: Project, ticket: str) -> str:
        """The MR/PR title and commit subject: `type(scope): title`, type and scope from the plan."""
        title = self._board.titles(Path(project.workspace), project.name).get(ticket, "")
        repo = self._worktrees.repo(project, ticket).name
        return mr_title(Path(project.workspace), ticket, title, repo)

    def _apply_rules(self, project: Project, mr: MrRecord) -> None:
        """The repo's MR rules, once per MR/PR (a new one, or one opened before the rules on its next check):
        the title `type(scope): title`, assigned to the signed-in user (whoever runs Limo) and the repo's
        labels (Settings). Once only, so a later hand-over or label change on the host stays; the title is
        also rewritten on every push. A host error only logs, and it is tried again on the next check."""
        host_project, _ = self._host_project(project, mr.ticket)
        repo = self._worktrees.repo(project, mr.ticket).name
        labels = tuple(self._labels.get(project.id, repo)) if self._labels is not None else ()
        changes = MrChanges(title=self._title(project, mr.ticket), labels=labels, assignee="me")
        try:
            self._host.update_merge_request(host_project, mr.number, changes)
        except HostError as e:
            log.warning("MR %s of %s: rules not applied: %s", mr.number, mr.ticket, e)
            return
        self._mrs.set_ruled(mr.id)

    def _describe(self, project: Project, ticket: str, number: int) -> None:
        """Write the MR/PR title (`type(scope): title`) and description (the ticket, the issue it closes,
        Problem, Solution, files changed, review). A host error only logs: the push stands either way."""
        workspace = Path(project.workspace)
        issues = {t: r.number for t, r in self._issues.for_project(project.id).items()}
        board = self._board.board_json(workspace, project.name)
        text = mr_description(workspace, ticket, board, issues, self._closes(project, ticket))
        host_project, _ = self._host_project(project, ticket)
        try:
            changes = MrChanges(description=text, title=self._title(project, ticket))
            self._host.update_merge_request(host_project, number, changes)
        except HostError as e:
            log.warning("MR %s of %s: description not written: %s", number, ticket, e)

    def _ask_now(self, project: Project, ticket: str) -> None:
        """Ask the reviewers as soon as the MR is opened or a fix is pushed; in a repo with CI and
        `after_pipeline`, the MR check asks them once its pipeline passed instead (a red one goes to a fix
        pass first: reviewers never review code its own tests fail)."""
        if self._waits_for_pipeline(project):
            return
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is not None and mr.ask_pending:
            self._ask(project, mr)
            self._mrs.set_ask_pending(mr.id, "")

    def _ask(self, project: Project, mr: MrRecord) -> None:
        """Ask the repo's reviewers (Settings) to review and approve, with only the checks to make; after a
        fix pass, its answers with a request to check those items, and with no reviewers set the commenters.
        Never when the MR is approved, or when its head is the one they were last asked about: a reviewer
        bot's "still working" reply or edited verdict starts a fix pass that changes nothing, and asking
        again made it reply again, round after round. A host error only logs."""
        workspace = Path(project.workspace)
        repo = self._worktrees.repo(project, mr.ticket)
        users = self._reviewers.get(project.id, repo.name)
        answers = None
        if mr.ask_pending == "fix":
            review = latest_review(workspace, mr.ticket)
            authors = REVIEW_AUTHOR.findall(review[1]) if review else []
            users = users or list(dict.fromkeys(authors))
            answers = fix_answers(workspace, mr.ticket, mr.answered)
        host_project, _ = self._host_project(project, mr.ticket)
        try:
            status = self._host.merge_request_status(host_project, mr.number)
            if status.approved:
                return
            if status.head_sha and status.head_sha == mr.asked_sha:  # nothing new to review since last asked
                if answers is not None:  # a fix pass with no code change: its answers still need a reader
                    self._answers_only(project, mr, host_project, users, answers)
                return
            asked = self._host.request_review(host_project, mr.number, users) if users else []
            if mr.ask_pending == "catchup":
                text = _ask_after_catch_up(asked)
                self._mrs.log(mr.id, "Asked to approve again after merging the latest default branch")
            elif mr.ask_pending == "fix":  # after a fix pass: check its items, never a fresh full review
                text = _ask_again(asked, answers[1] if answers else "")
                said = f"with the answers of round {answers[0]}" if answers else "with no answers found"
                self._mrs.log(mr.id, f"Asked to review the fix again, {said}")
            else:
                text = _ask(asked, mr.ticket)
                who = ", ".join(f"@{u}" for u in asked)
                self._mrs.log(mr.id, f"Asked {who} to review" if who else "Asked for a review")
            self._host.comment_merge_request(host_project, mr.number, f"{LIMO_MARK}\n{text}")
            self._mrs.set_asked(mr.id, status.head_sha)
            if answers is not None:
                self._mrs.set_answered(mr.id, answers[0])
                self._leave_questions(project, mr, answers[1])
        except HostError as e:
            log.warning("MR %s of %s: review not requested: %s", mr.number, mr.ticket, e)

    def _answers_only(
        self,
        project: Project,
        mr: MrRecord,
        host_project: HostProject,
        users: list[str],
        answers: tuple[int, str],
    ) -> None:
        """A fix pass that pushed no commit: ask the reviewers to check its answers, once per streak of such
        rounds (a second one in a row only posts the answers: a reviewer bot's edits cannot loop). Its ❓
        items go to the Inbox."""
        k, text = answers
        if mr.quiet_asked and mr.quiet_asked == mr.answered:
            note = f"{LIMO_MARK}\nThe agent's answers (no code change):\n\n{text}"
            self._host.comment_merge_request(host_project, mr.number, note)
            self._mrs.log(mr.id, f"Answers of round {k} posted (no code change; reviewers asked last round)")
        else:
            asked = self._host.request_review(host_project, mr.number, users) if users else []
            body = _ask_again(asked, text, changed=False)
            self._host.comment_merge_request(host_project, mr.number, f"{LIMO_MARK}\n{body}")
            self._mrs.set_quiet_asked(mr.id, k)
            self._mrs.log(mr.id, f"Asked to check the answers of round {k} (no code change)")
        self._mrs.set_answered(mr.id, k)
        self._leave_questions(project, mr, text)

    def _leave_questions(self, project: Project, mr: MrRecord, answers: str) -> None:
        """A fix pass's ❓ items go to the resolver first, which answers what an agent can (a log, a fact in
        the repo) and escalates only the rest; without it (or when it does not take them) each becomes an
        Inbox to-do of the ticket, linked to the MR (once)."""
        found = questions(answers)
        if not found:
            return
        if self._route_questions is not None and self._route_questions(project, mr.ticket, found):
            self._mrs.log(
                mr.id, f"The fix pass asked {len(found)} question(s): the resolver takes them first"
            )
            return
        if self._todos is None:
            return
        repo = self._worktrees.repo(project, mr.ticket)
        subject = TodoSubject(project.id, repo.name, mr.ticket)
        still_open = {t.body for t in self._todos.open_for(subject)}
        self._todos.add(subject, [q for q in found if q not in still_open], mr.url)

    def _open_auto_merge(self, project: Project, mr: MrRecord, waiting: bool) -> None:
        """A new MR: auto-merge on when its repo sets it, once its depends_on tickets are done (`waiting`:
        later, by release_auto_merge). A refusal (no pipeline yet) is retried on the next check."""
        if waiting:
            self._mrs.set_auto_merge_pending(mr.id, True)
            self._mrs.set_auto_merge(mr.id, "waiting")
            self._mrs.log(mr.id, WAITING)
        elif self._auto_merge_on(project, mr.ticket):
            host_project, _ = self._host_project(project, mr.ticket)
            self._auto_merge(host_project, mr)
        else:
            self._mrs.set_auto_merge(mr.id, "off")
            self._mrs.log(mr.id, OFF)

    def _auto_merge_on(self, project: Project, ticket: str) -> bool:
        """The ticket's repo opens its MRs with auto-merge on (Settings)."""
        store = self._auto_merge_repos
        return store is not None and store.get(project.id, self._worktrees.repo(project, ticket).name)

    def _auto_merge(self, host_project: HostProject, mr: MrRecord) -> None:
        """Ask the host to turn auto-merge on; a refusal is kept with the host's reason (shown on the ticket)
        and retried on the next check (e.g. GitLab before the MR's pipeline exists)."""
        try:
            done = self._host.enable_auto_merge(host_project, mr.number)
        except HostError as e:
            log.warning("auto-merge not enabled for %s MR %s: %s", mr.ticket, mr.number, e)
            self._mrs.set_auto_merge(mr.id, "refused", str(e)[:300])
            self._mrs.log(mr.id, f"The host refused auto-merge; tried again on each check: {str(e)[:300]}")
            return
        self._mrs.set_auto_merge(mr.id, "on")
        if done == "merged":
            self._mrs.log(mr.id, "Ready to merge already, so the host would not set auto-merge: merged it")
        else:
            self._mrs.log(mr.id, "Auto-merge turned on")

    def release_auto_merge(self, project: Project, unblocked: set[str]) -> None:
        """Turn auto-merge on for MRs/PRs that waited on depends_on tickets which are now all done."""
        for mr in self._mrs.open_for(project.id):
            if mr.auto_merge_pending and mr.ticket in unblocked:
                self._mrs.log(mr.id, "The tickets it depends on are done")
                if self._auto_merge_on(project, mr.ticket):
                    host_project, _ = self._host_project(project, mr.ticket)
                    self._auto_merge(host_project, mr)
                else:
                    self._mrs.set_auto_merge(mr.id, "off")
                    self._mrs.log(mr.id, OFF)
                self._mrs.set_auto_merge_pending(mr.id, False)

    def retrying(self, project_id: str) -> frozenset[str]:
        """Tickets whose failed pipeline runs again after a fix pass found nothing to change: not stuck
        while that retry runs (a green one sends the ticket back to review)."""
        return frozenset(
            m.ticket
            for m in self._mrs.open_for(project_id)
            if m.needs_push and m.retried_sha and m.retried_sha == m.checked_sha
        )

    def poll(
        self, project: Project, busy: frozenset[str] = frozenset(), tried: frozenset[str] = frozenset()
    ) -> PollResult:
        """Merged MRs → done; new review comments, a conflict with the default branch or a failed pipeline →
        a Build fix pass (status planned) with them; else reviewers still due are asked.
        Comments are read in any status but while a run of the ticket is under way (`busy`): one left in
        Build or Verify by a stopped run or an escalation still gets them, merged with the fix still due.
        Conflicts and CI are checked only in review, but for a ticket a red pipeline sent to Build whose
        MR is green again (back to review) or whose fix pass (`tried`) found nothing to change (the failed
        jobs run again, once per head). An archived requirement's MRs are left alone."""
        states, _ = self._board.read(Path(project.workspace), project.name)
        statuses = {s.id: s.status for s in states}
        archived = self._board.archived(Path(project.workspace), project.name)
        result = PollResult(merged=[], changes_requested=[], commented=[], waiting=[])
        failed: list[HostError] = []
        for mr in [m for m in self._mrs.open_for(project.id) if m.ticket not in archived]:
            host_project, _ = self._host_project(project, mr.ticket)
            status = self._status(host_project, mr, failed)
            if status is None:
                continue
            if status.state != "merged" and mr.ticket in busy:
                self._mrs.log(mr.id, "Not checked: a run of this ticket is under way", "check")
                result.waiting.append(mr.ticket)  # its comments wait for the next check
                continue
            if status.state != "merged" and statuses.get(mr.ticket) in FINISHED:
                continue
            if status.state == "open":
                self._note_open(project, host_project, mr, status)
                opened = self._open_moves(project, mr, status, _PollPass(statuses, tried, result))
                if opened is None:
                    continue
                mr = opened
            outcome = self._check(project, mr, status, statuses.get(mr.ticket))
            _record(result, mr.ticket, outcome)
            said = self._log_decision(project, mr, status, statuses.get(mr.ticket), outcome)
            if said is not None:
                skip = _not_stalled(outcome, statuses.get(mr.ticket))
                self._watch(project, mr, status, said, skip)
        if failed:
            raise PollFailed(result) from failed[0]
        return result

    def _log_decision(
        self, project: Project, mr: MrRecord, status: MrStatus, ticket_status: str | None, outcome: str
    ) -> tuple[str, int] | None:
        """One line per check on the ticket: what it decided, and when nothing, what the MR waits for.
        Returns it with how many checks in a row said it with nothing new between."""
        if outcome == "merged":
            return None
        said = _DECIDED.get(outcome)
        if said is None:
            said = self._waiting_for(project, mr, status, ticket_status)
        return said, self._mrs.log(mr.id, said, "check")

    def _watch(
        self,
        project: Project,
        mr: MrRecord,
        status: MrStatus,
        said: tuple[str, int],
        skip: str,
    ) -> None:
        """Every check: what it decided about handing the MR to the resolver, on the ticket and in the engine
        log, so a quiet MR always says why nothing moves. `skip`: why it cannot be stalled ('' : it can)."""
        watch = skip or self._stall(project, mr, status, *said)
        self._mrs.set_watch(mr.id, watch)
        log.info("%s MR !%s check: %s · resolver: %s", mr.ticket, mr.number, said[0], watch)

    def _stall(self, project: Project, mr: MrRecord, status: MrStatus, said: str, checks: int) -> str:
        """STALL_CHECKS checks in a row with nothing new (no event, the same state): the resolver reads the
        history and acts (ask to approve, reply, a fix pass, rerun CI, or wait). Up to STALL_TRIES tries on
        the same stuck state (head + what the checks say), then a person; also past the review round limit.
        Returns what it decided, for the ticket's resolver line (shown every check)."""
        if self._route_stall is None:
            return "Not handed: no resolver hand-over in this engine"
        blocked = self._stall_block(project, mr.ticket) if self._stall_block else ""
        if blocked:
            return f"Not handed: {blocked}"
        if checks < STALL_CHECKS:
            return f"Quiet {checks} of {STALL_CHECKS} checks: the resolver looks after {STALL_CHECKS}"
        if mr.stall_wait_until and datetime.now(UTC).isoformat() < mr.stall_wait_until:
            return f"Not handed: the resolver asked to wait until {mr.stall_wait_until[:16]} UTC"
        key = f"{status.head_sha}:{said}"
        tries = mr.stall_tries if mr.stall_key == key else 0
        if tries > STALL_TRIES:
            return f"Not handed: a person has it (the resolver tried {STALL_TRIES}× on this state)"
        person = tries == STALL_TRIES
        lines = self._history_lines(project, mr)
        handed, why = self._route_stall(project, mr.ticket, lines, person)
        if not handed:
            return f"Not handed: {why}"
        self._mrs.set_stall(mr.id, key, tries + 1)
        who = "a person decides (the resolver tried)" if person else f"the resolver (try {tries + 1})"
        self._mrs.log(mr.id, f"Nothing new for {checks} checks in a row: handed to {who}")
        return f"Handed to {who}: {why}"

    def _history_lines(self, project: Project, mr: MrRecord) -> list[str]:
        """The ticket's merge log, newest first: what each check and move did."""
        log = self._mrs.log_for_ticket(project.id, mr.ticket, STALL_LOG)
        return [
            f"- {e.at[:16]} !{e.number} [{e.kind}] {e.text}"
            + (f" (×{e.tries}, last {e.last_at[:16]})" if e.tries > 1 else "")
            for e in log
        ]

    def stall_wait(self, project: Project, ticket: str, minutes: int) -> bool:
        """The resolver judged a stalled MR needs only time (a reviewer still at work): no stall hand-over
        before then."""
        mr = self._mrs.open_for_ticket(project.id, ticket)
        if mr is None:
            return False
        until = datetime.now(UTC) + timedelta(minutes=max(1, min(minutes, 24 * 60)))
        self._mrs.set_stall_wait(mr.id, until.isoformat())
        self._mrs.log(mr.id, f"The resolver waits {minutes} min before looking again")
        return True

    def _waiting_for(
        self, project: Project, mr: MrRecord, status: MrStatus, ticket_status: str | None
    ) -> str:
        """A check that changed nothing: why, in the words of what the MR waits for."""
        if ticket_status != "review":
            return f"Nothing to do: the ticket is in {ticket_status or 'no status'} (its fix is pushed first)"
        waits = [_CI_WAIT.get(status.ci, f"pipeline {status.ci}")]
        if not status.approved:
            waits.append(
                "waiting for approval" + (" (reviewers asked once it passes)" if mr.ask_pending else "")
            )
        elif status.ci in ("success", "none"):
            waits.append("approved: " + ("the host merges it" if status.auto_merge else "a person merges it"))
        if self._rounds is not None and self._rounds.review_rounds(project.id, mr.ticket)[1]:
            waits.append("the review-round escalation in the Inbox is open: you decide")
        return "Nothing to do: " + "; ".join(waits)

    def _push_stranded(self, project: Project, mr: MrRecord, ticket_status: str | None) -> None:
        """Commits a fix pass left on the branch without getting the ticket back to review (it stopped, or
        the resolver has it) go out as they are, so the pipeline runs on them and the next pass, the resolver
        or a person sees its result. No commit is made and nobody is asked: that waits for review."""
        if not mr.needs_push or ticket_status == "review" or self._held(project, mr.ticket):
            return
        workspace = self._worktrees.path(project, mr.ticket)
        try:
            if not workspace.is_dir() or self._git.ahead(workspace, mr.branch) == 0:
                return
            self._git.push(workspace, mr.branch)
        except GitError as e:
            self._mrs.log(mr.id, f"Commits a fix pass left unpushed were not pushed: {str(e)[:300]}")
            return
        self._mrs.log(mr.id, "Pushed the commits a fix pass left unpushed, so the pipeline runs on them")

    def _open_moves(
        self,
        project: Project,
        mr: MrRecord,
        status: MrStatus,
        poll: "_PollPass",
    ) -> MrRecord | None:
        """An open MR's own moves before its check: stranded commits pushed, uncommitted edits back to
        Build (None: nothing more to check this time), a green MR's ticket back to review or its failed
        jobs run again. Returns the MR as it now stands."""
        statuses, result = poll.statuses, poll.result
        mr = self._settle_retry(mr, status)
        self._push_stranded(project, mr, statuses.get(mr.ticket))
        if self._resume_uncommitted(project, mr, statuses.get(mr.ticket)):
            statuses[mr.ticket] = "planned"
            result.changes_requested.append(mr.ticket)
            return None
        moved = self._unpark(project, mr, status, statuses.get(mr.ticket), mr.ticket in poll.tried)
        if moved == "retried":
            result.retried.append(mr.ticket)
        elif moved == "unparked":
            result.unparked.append(mr.ticket)
            statuses[mr.ticket] = "review"
            return self._mrs.open_for_ticket(project.id, mr.ticket) or mr
        return mr

    def _settle_retry(self, mr: MrRecord, status: MrStatus) -> MrRecord:
        """A run of the failed jobs again (the engine's or the resolver's) holds its ticket from builds only
        while it runs: once the head's pipeline ended, or the head moved on, the mark goes, whatever path
        the ticket takes next (TKT-274: a resolver rerun's mark outlived its pipeline and held the ticket
        in Build with no run for 9 h). A red end stays marked so the jobs are not run a third time."""
        head = status.head_sha
        if not mr.retried_sha or mr.retried_sha != mr.checked_sha or status.ci == "running":
            return mr
        if head != mr.retried_sha:
            value = ""
        elif status.ci == "failed":
            value = f"failed:{head}"
            self._mrs.log(
                mr.id, f"The pipeline failed again on {head[:8]} after the retry: the resolver decides"
            )
        else:
            value = f"ended:{head}"
        self._mrs.set_retried(mr.id, value)
        return replace(mr, retried_sha=value)

    def _resume_uncommitted(self, project: Project, mr: MrRecord, ticket_status: str | None) -> bool:
        """A ticket in review with no push due whose worktree holds uncommitted edits (a fix pass that
        stopped, then went back to review): they are on no MR and nothing would ever ship them. Back to
        Build for a fix pass that finishes and checks them, with the review they answer; its push asks the
        reviewers again."""
        if ticket_status != "review" or mr.needs_push:
            return False
        workspace = self._worktrees.path(project, mr.ticket)
        try:
            files = _edits(self._git.dirty_paths(workspace)) if workspace.is_dir() else []
        except GitError:
            return False
        if not files:
            return False
        shown = ", ".join(files[:10]) + (f" and {len(files) - 10} more" if len(files) > 10 else "")
        note = (
            f"A fix pass left uncommitted edits in {shown}: they are not on the MR. Finish them (the review"
            " they answer is above), run the pre-review gate, and finish as built so they are pushed."
        )
        root = Path(project.workspace)
        previous = latest_review(root, mr.ticket)
        _write_review(root, mr.ticket, [ReviewComment("", note)], previous[1] if previous else "")
        reason = f"MR !{mr.number}: uncommitted edits in the worktree, not on the MR: Build finishes them"
        self._board.set_status(TicketRef(root, project.name, mr.ticket), "planned", reason)
        self._mrs.set_needs_push(mr.id, True)
        self._mrs.log(mr.id, f"Uncommitted edits found in {shown}: a Build fix pass finishes and pushes them")
        return True

    def _unpark(
        self,
        project: Project,
        mr: MrRecord,
        status: MrStatus,
        ticket_status: str | None,
        tried: bool,
    ) -> str:
        """A ticket a red pipeline (or a conflict) sent to Build, with no reviewer comment waiting and nothing
        left unpushed or uncommitted (a fix pass that stopped keeps its edits in the worktree): when its MR
        is green and mergeable now (the pipeline passed on a retry, or the fix pass found nothing to
        change), the fix is not needed: back to review ('unparked'), where the reviewers are asked and
        auto-merge goes on. When the fix pass ran (`tried`) and left the same red head, the failed jobs run
        again once ('retried': a job that timed out or flaked); if they fail again the incident and
        resolver take it from there."""
        if ticket_status != "planned" or not mr.needs_push or not self._engine_findings_only(project, mr):
            return ""
        if not self._parked_by_engine(project, mr.ticket) or (
            self._rounds is not None and self._rounds.decision_pending(project.id, mr.ticket)
        ):
            return ""  # the resolver or a person sent it to Build: that decision holds until its run
        workspace = self._worktrees.path(project, mr.ticket)
        try:
            if workspace.is_dir() and self._git.ahead(workspace, mr.branch) > 0:
                return ""  # a fix waits to be pushed: its own pipeline decides
            if workspace.is_dir() and _edits(self._git.dirty_paths(workspace)):
                return ""  # a stopped fix pass left its edits uncommitted: the next pass ships them
        except GitError:
            return ""
        if self._conflict_note(project, mr.ticket):
            return ""
        if status.ci == "success":
            ref = TicketRef(Path(project.workspace), project.name, mr.ticket)
            why = f"MR !{mr.number}: the pipeline passed on {status.head_sha[:8]}, nothing left to fix"
            self._board.set_status(ref, "review", f"{why}: back to review")
            self._mrs.set_needs_push(mr.id, False)
            self._mrs.log(
                mr.id,
                f"The pipeline passed on {status.head_sha[:8]} with nothing left to fix: back to review",
            )
            return "unparked"
        if status.ci == "failed" and status.head_sha == mr.checked_sha:
            return "retried" if self._retry_failed(project, mr, status, tried) else ""
        return ""

    def _retry_failed(self, project: Project, mr: MrRecord, status: MrStatus, tried: bool) -> bool:
        """The pipeline is red on the head the fix pass left as it was: run its failed jobs again, once."""
        head = status.head_sha  # a retry that ended red is marked failed:<head> by _settle_retry
        if not tried or mr.retried_sha == f"failed:{head}":
            return False
        host_project, _ = self._host_project(project, mr.ticket)
        try:
            retried = self._host.retry_pipeline(host_project, mr.number)
        except HostError as e:
            self._mrs.log(mr.id, f"The failed pipeline was not run again: {str(e)[:300]}")
            return False
        if not retried:
            return False
        self._mrs.set_retried(mr.id, head)
        self._mrs.log(mr.id, f"The fix pass found nothing to change on {head[:8]}: ran the failed jobs again")
        return True

    def _parked_by_engine(self, project: Project, ticket: str) -> bool:
        """The ticket's latest move was the engine's own (a check that found a red pipeline or a conflict),
        not a run's decision (the resolver's, or a person's pick of it) nor a person's."""
        if self._moves is None:
            return True
        moves = self._moves.for_ticket(project.name, ticket)
        return bool(moves) and moves[0].by == "limo" and not moves[0].run_id

    def _engine_findings_only(self, project: Project, mr: MrRecord) -> bool:
        """The fix due answers only what the engine found (a red pipeline, a conflict), no reviewer's
        comment: '- @author: …' lines are a person's."""
        review = latest_review(Path(project.workspace), mr.ticket)
        return review is not None and not any(line.startswith("- @") for line in review[1].splitlines())

    def _note_open(self, project: Project, host_project: HostProject, mr: MrRecord, status: MrStatus) -> None:
        """An open MR: the repo's rules once, then what the host says (approved, auto-merge)."""
        if not mr.ruled:
            self._apply_rules(project, mr)
        self._note_host_state(project, host_project, mr, status)

    def _status(self, host_project: HostProject, mr: MrRecord, failed: list[HostError]) -> MrStatus | None:
        """The MR's state on the host; None when the call failed: logged on the ticket and kept in `failed`,
        so the other MRs are still checked."""
        try:
            return self._host.merge_request_status(host_project, mr.number)
        except HostError as e:
            self._mrs.log(mr.id, f"Check failed, tried again on the next one: {str(e)[:300]}")
            failed.append(e)
            return None

    def _note_host_state(
        self, project: Project, host_project: HostProject, mr: MrRecord, status: MrStatus
    ) -> None:
        """Record what the host says (approved, auto-merge on) for the ticket card; an MR opened before the
        setting, or one the host refused before (no pipeline yet), gets auto-merge now."""
        if mr.approved != status.approved:
            self._mrs.set_approved(mr.id, status.approved)
            self._mrs.log(mr.id, "Approved" if status.approved else "Approval withdrawn")
        if status.auto_merge:
            state = ("on", "")
            self._mrs.log(mr.id, _merge_wait(status))
        elif mr.auto_merge_pending:
            state = ("waiting", "")
            self._mrs.log(mr.id, WAITING)
        elif not self._auto_merge_on(project, mr.ticket):
            state = ("off", "")
            self._mrs.log(mr.id, OFF)
        elif mr.auto_merge == "refused" and status.ci in ("failed", "running"):
            self._mrs.log(mr.id, "Auto-merge is asked for again once the pipeline is green")
            return  # the host refuses it on a red or unfinished pipeline: asking each check fills the log
        else:
            self._auto_merge(host_project, mr)
            return
        if (mr.auto_merge, mr.auto_merge_error) != state:
            self._mrs.set_auto_merge(mr.id, *state)

    def _check(self, project: Project, mr: MrRecord, status: MrStatus, ticket_status: str | None) -> str:
        """One open MR: 'merged', 'commented' (new comments → fix pass), 'problems' (conflicts or a red
        pipeline → fix pass) or '' (nothing to do; reviewers still due are asked)."""
        workspace = Path(project.workspace)
        ref = TicketRef(workspace, project.name, mr.ticket)
        if status.state == "merged":
            self._mrs.set_state(mr.id, "merged")
            self._mrs.log(mr.id, "Merged")
            self._board.set_status(ref, "done", f"MR !{mr.number} merged")
            return "merged"
        taken = self._take_comments(project, mr, status)
        seen = _bodies(status.change_requests)
        if seen != mr.seen:  # after the fix pass got them: an edit is never lost
            self._mrs.set_seen(mr.id, seen)
        if taken:
            return taken
        if ticket_status != "review":
            return ""  # back in Build or Verify: conflicts and CI are checked once its fix is pushed
        problems, reason = self._problems(project, mr, status)
        if problems:
            pending = latest_review(workspace, mr.ticket) if mr.needs_push else None  # asks not pushed yet
            carried = pending[1] if pending else ""
            _write_review(workspace, mr.ticket, [ReviewComment("", p) for p in problems], carried)
            self._board.set_status(ref, "planned", f"MR !{mr.number}: {reason}: Build fixes it")
            self._mrs.set_needs_push(mr.id, True)
            self._mrs.set_checked(mr.id, status.head_sha)
            return "pipeline" if reason == "pipeline failed" else "problems"
        if mr.ask_pending and self._pipeline_ready(project, mr, status):
            if self._caught_up(project, mr, "before asking the reviewers") and self._waits_for_pipeline(
                project
            ):
                return ""  # its pipeline runs again on the new head; the reviewers are asked once it passes
            self._ask(project, mr)
            self._mrs.set_ask_pending(mr.id, "")
        elif self._ready_but_behind(status) and self._caught_up(project, mr, "approved but behind"):
            self._mrs.set_ask_pending(mr.id, "catchup")  # a host that resets approvals on push asks again
            return ""
        if status.head_sha != mr.checked_sha and status.ci != "running":
            # only a final result: a head marked while its pipeline ran would hide that pipeline's failure
            self._mrs.set_checked(mr.id, status.head_sha)
        return ""

    @staticmethod
    def _ready_but_behind(status: MrStatus) -> bool:
        """Approved and green: the only thing that may still keep it from merging is an old base."""
        return status.approved and status.ci in ("success", "none")

    def _caught_up(self, project: Project, mr: MrRecord, why: str) -> bool:
        """Merge the latest default branch into the MR branch and push, when it is behind (no agent: the
        merge is clean, conflicts went to Build before this). Only right before the reviewers are asked and
        when the MR is approved and green: catching up on every move of the default branch would reset
        approvals on hosts that do so on push."""
        base = self._worktrees.repo(project, mr.ticket).default_branch
        try:
            if self._held(project, mr.ticket) or not self._worktrees.behind_base(project, mr.ticket):
                return False
            if not self._push(project, mr.ticket):
                return False
        except (GitError, ExternalError) as e:
            log.warning("MR %s of %s: not caught up with %s: %s", mr.number, mr.ticket, base, e)
            return False
        self._mrs.log(mr.id, f"Merged the latest {base} into the branch and pushed ({why})")
        return True

    def _waits_for_pipeline(self, project: Project) -> bool:
        return self._after_pipeline and has_ci(Path(project.workspace))

    def _pipeline_ready(self, project: Project, mr: MrRecord, status: MrStatus) -> bool:
        """Whether reviewers may be asked now: the pipeline passed, or this repo's MRs do not wait for it."""
        if not self._waits_for_pipeline(project) or status.ci == "success":
            return True
        if status.ci == "none" and mr.checked_sha == status.head_sha:
            return True  # still no pipeline a poll later: none is coming for this push
        if mr.checked_sha != status.head_sha:
            self._mrs.log(mr.id, f"Reviewers are asked once the pipeline passes ({status.ci})")
        return False

    def _take_comments(self, project: Project, mr: MrRecord, status: MrStatus) -> str:
        """New (or edited) MR comments → a review report and a fix pass: 'commented'; past the review
        round limit 'capped' (no fix pass: a person decides); '' when there are none or only status
        replies ("still working", "LGTM": logged, nothing to fix)."""
        workspace = Path(project.workspace)
        fresh = new_since(status.change_requests, mr.last_review_id)
        found = _edited(status.change_requests, mr.seen, fresh) + fresh  # a placeholder replaced by findings
        new = [c for c in found if not no_action(c.body)]
        last = fresh[-1].id if fresh else mr.last_review_id
        if found and not new:
            who = ", ".join(sorted({f"@{c.author}" for c in found if c.author})) or "a reviewer"
            self._mrs.log(mr.id, f"Ignored a status reply from {who}: no fix pass")
            self._mrs.set_review(mr.id, last, mr.needs_push)
        if not new:
            return ""
        pending = latest_review(workspace, mr.ticket) if mr.needs_push else None
        _write_review(workspace, mr.ticket, new, pending[1] if pending else "")
        self._mrs.set_review(mr.id, last, True)
        hold = self._hold(project, mr)
        if hold:
            return hold
        authors = ", ".join(sorted({f"@{c.author}" for c in new if c.author})) or "a reviewer"
        ref = TicketRef(workspace, project.name, mr.ticket)
        self._board.set_status(
            ref, "planned", f"New comments on MR !{mr.number} from {authors}: Build fixes them"
        )
        return "commented"

    def _hold(self, project: Project, mr: MrRecord) -> str:
        """No fix pass on its own once the MR had as many review rounds as allowed since a person last
        decided: 'capped' (the runner opens the Inbox escalation), 'held' (it is open already: the new
        comments wait in the review report for the fix pass a person sends), else ''."""
        if not self._round_limit or self._rounds is None:
            return ""
        decided, waiting = self._rounds.review_rounds(project.id, mr.ticket)
        if waiting:
            return "held"
        review = latest_review(Path(project.workspace), mr.ticket)
        if review is None or review[0] <= self._round_limit * (decided + 1):
            return ""
        self._mrs.log(mr.id, f"{review[0] - 1} review rounds: a person decides in the Inbox")
        return "capped"

    def _problems(self, project: Project, mr: MrRecord, status: MrStatus) -> tuple[list[str], str]:
        """What keeps the MR from merging that a fix pass can repair: files that conflict with the latest
        default branch (checked locally, every poll: the default branch moves) and a failed pipeline on the
        head commit (once per head)."""
        problems: list[str] = []
        reasons: list[str] = []
        conflict = self._conflict_note(project, mr.ticket)
        if conflict:
            problems.append(conflict)
            reasons.append(f"conflicts with {self._worktrees.repo(project, mr.ticket).default_branch}")
        if status.ci == "failed" and status.head_sha != mr.checked_sha:
            jobs = "\n\n".join(status.ci_failed) or "see the MR's pipeline"
            problems.append(
                f"The pipeline failed on {status.head_sha[:8]}. Each failed job, with the last lines of its"
                f" log:\n\n{jobs}\n\nFind the cause in those lines, reproduce it locally when the job can run"
                " here (lint, build, tests), fix it, then run the tests. A job that cannot run here: fix what"
                " its log shows."
            )
            reasons.append("pipeline failed")
        return problems, " and ".join(reasons)

    def _conflict_note(self, project: Project, ticket: str) -> str:
        """The files that conflict with the latest default branch, as a line for the fix pass; '' if none."""
        base = self._worktrees.repo(project, ticket).default_branch
        try:
            files = self._worktrees.conflicts(project, ticket)
        except GitError as e:
            log.warning("%s: conflicts not checked: %s", ticket, e)
            return ""
        if not files:
            return ""
        return (
            f"Merge conflicts with origin/{base} in: {', '.join(files)}. The fix pass starts with that merge"
            " in progress (conflict markers in those files): resolve each conflict keeping both sides'"
            " intent, then run the tests."
        )


WAITING = "Auto-merge waits until the tickets this one depends on are done"
OFF = "Auto-merge is off for this repo (Settings › repo › Auto-merge): a person merges it"


# What a check decided, by its outcome ('' and 'merged' are said elsewhere).
def _not_stalled(outcome: str, ticket_status: str | None) -> str:
    """Why a check's MR is not a stall candidate: the check moved it, or the ticket is not in review."""
    if outcome not in ("", "held"):
        return f"Not stalled: this check sent it on ({outcome})"
    if ticket_status != "review":
        return f"Not stalled: the ticket is in {ticket_status or 'no status'}"
    return ""


_DECIDED = {
    "commented": "New review comments: sent on (triage, then a fix pass)",
    "pipeline": "The pipeline failed: sent on (triage, then a fix pass)",
    "problems": "Conflicts with the default branch: Build fixes them",
    "capped": "New review comments past the round limit: a person decides in the Inbox",
    "held": "New review comments wait: the review-round escalation in the Inbox is open, you decide",
}
_CI_WAIT = {
    "success": "pipeline passed",
    "running": "pipeline running",
    "none": "no pipeline",
    "failed": "pipeline failed (already sent to a fix pass on this commit)",
}


def _merge_wait(status: MrStatus) -> str:
    """Auto-merge is on but the host has not merged yet: what it may still wait for."""
    ci = {"none": "no pipeline", "running": "pipeline running", "success": "pipeline passed"}.get(
        status.ci, "pipeline failed"
    )
    review = "approved" if status.approved else "not approved yet"
    return f"Auto-merge is on; the host merges once its rules pass ({ci}, {review})"
