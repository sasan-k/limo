"""Requirement documents (RQ-n): intake, the manual "Create tickets" spec run, its questions, and status."""

import json
import logging
import re
import shutil
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from limo.agents.guide_context import GUIDE_FILE
from limo.agents.models import Run, RunIn
from limo.agents.service import RunService
from limo.artifacts.models import review_of
from limo.artifacts.service import ArtifactReviews
from limo.common.errors import Conflict, ExternalError, NotFound, Unprocessable
from limo.events.bus import EventBus
from limo.hosts.ports import HostError, HostProject, LinkedWork, RepoHost
from limo.inbox.models import InboxItem
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.requirements.archive import RequirementArchive
from limo.requirements.cancel import RequirementCancel
from limo.requirements.images import IMAGES, decode_images, image_file, save_images, saved_images
from limo.requirements.importing import (
    DIGEST_LIMIT,
    STARTED_FILE,
    IssueSource,
    issue_hash,
    issue_number,
    read_source,
    request_body,
    source_lines,
    started_note,
    started_text,
)
from limo.requirements.models import (
    ArchiveResult,
    Requirement,
    RequirementDetail,
    RequirementFile,
    RequirementIn,
    RequirementStatus,
    RequirementTicket,
    SourceChange,
    SpecRun,
)
from limo.requirements.paths import requirements_dir, rq_dir
from limo.requirements.publish import RequirementPublisher
from limo.requirements.questions import answer, open_questions
from limo.requirements.repo import RequirementRepo, RequirementRow
from limo.requirements.revise import add_feedback, keep_tickets, prune_briefs
from limo.runner.repo import QueueRepo
from limo.runner.tickets import TicketBoard
from limo.vcs.git import GitError, GitOps
from limo.vcs.ticket_branches import ContinuedBranch, TicketBranchRepo

log = logging.getLogger(__name__)

RQ_ID = re.compile(r"^RQ-\d+$")
ITEM = re.compile(r"^q\.([a-z0-9][a-z0-9-]*)\.(RQ-\d+)\.(Q-\d+)$")
FRONT = re.compile(r"\A---\n.*?\n---\n", re.S)
TITLE = re.compile(r"^#\s+(?:RQ-\d+\s*[—:-]\s*)?(.+)$", re.M)
FINISHED = ("done", "abandoned")
CHECKBOX = re.compile(r"^\s*[-*] \[([ xX])\]", re.M)
EDITABLE = ("new",)
STARTABLE = ("new", "failed")


def _body(request: str) -> str:
    return FRONT.sub("", request, count=1).lstrip("\n")


def _check_body(body: str) -> None:
    if not body.strip():
        raise Unprocessable("validation_error", "body must not be blank")


def _first_line(text: str) -> str:
    line = next((line for line in text.splitlines() if line.strip()), "")
    return line.strip().lstrip("#").strip()[:120] or "(empty)"


@dataclass(frozen=True)
class RequirementLinks:
    events: EventBus
    publisher: RequirementPublisher  # pushes the document's files to its review branch
    reviews: ArtifactReviews  # that branch's MR
    queue: QueueRepo  # tickets queued to plan: a requirement with one is past revising
    host: RepoHost  # reads the issue Import issue brings in
    git: GitOps  # reads a branch already started on it
    branches: TicketBranchRepo  # which ticket continues that branch
    cancel: RequirementCancel | None = None  # Cancel: the requirement and its tickets go
    archive: RequirementArchive | None = None  # Archive: off every view and the runner, nothing deleted


class RequirementService:
    def __init__(
        self,
        repo: RequirementRepo,
        projects: ProjectRepo,
        runs: RunService,
        board: TicketBoard,
        links: "RequirementLinks",
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._runs = runs
        self._board = board
        self._events = links.events
        self._publisher = links.publisher
        self._reviews = links.reviews
        self._queue = links.queue
        self._host = links.host
        self._git = links.git
        self._branches = links.branches
        self._cancel = links.cancel
        self._archive = links.archive
        self._lock = threading.RLock()

    # ---------- intake ----------
    def create(self, project_name: str, data: RequirementIn) -> Requirement:
        project = self._project(project_name)
        _check_body(data.body)
        images = decode_images(data.images)
        with self._lock:
            requirement = self._add(project, data.body, None, images=images)
        self._changed(project, requirement)
        return self._summary(project, self._row(project, requirement))

    def import_issue(self, project_name: str, issue: str) -> Requirement:
        """Import issue: an open issue on the project's (first) repo becomes a new requirement whose
        request.md holds its title, text and comments and names it as the source, and spec starts at once to
        make it one ticket (unless another spec is running). Each issue once."""
        project = self._project(project_name)
        number = issue_number(issue, project.git_url)
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        try:
            found = self._host.get_issue(hp, number)
        except HostError as e:
            raise ExternalError("host_error", f"could not read issue #{number}: {e}") from e
        if found.state != "open":
            raise Conflict("issue_closed", f"issue #{number} is closed")
        with self._lock:
            taken = self._imported(project, number)
            if taken is not None:
                raise Conflict("issue_imported", f"issue #{number} is already imported as {taken}")
            source, digest = self._started(project, hp, number, found.url)
            source = source.model_copy(update={"hash": issue_hash(found)})
            body = request_body(found) + (f"\n\n{started_note(source)}" if digest else "")
            requirement = self._add(
                project, body, source, {STARTED_FILE: started_text(source, digest)} if digest else {}
            )
            try:  # the issue is the ticket: spec adds what it lacks and puts it on the board
                self._start_spec(project, requirement)
            except Conflict:  # another requirement's spec is running: Create tickets starts it later
                pass
        self._changed(project, requirement)
        return self._summary(project, self._row(project, requirement))

    def _started(self, project: Project, hp: HostProject, number: int, url: str) -> tuple[IssueSource, str]:
        """The issue as a source, with the first branch already started on it (an MR/PR's before a bare
        branch's) and that branch's digest; no branch when the host or git cannot tell (logged, not fatal)."""
        bare = IssueSource(number=number, url=url)
        try:
            linked: list[LinkedWork] = self._host.linked_work(hp, number)
        except HostError as e:
            log.warning("issue #%s: linked branches not read: %s", number, e)
            return bare, ""
        base = project.repo().default_branch
        for work in linked:
            if work.branch == base or work.branch.startswith("limo/"):
                continue
            try:
                digest = self._git.branch_digest(Path(project.workspace), work.branch, base, DIGEST_LIMIT)
            except GitError as e:
                log.warning("issue #%s: branch %s not read: %s", number, work.branch, e)
                continue
            if digest is not None:
                return bare.model_copy(
                    update={"branch": work.branch, "pr": work.pr, "pr_url": work.pr_url}
                ), digest
        return bare, ""

    def _add(
        self,
        project: Project,
        body: str,
        source: IssueSource | None,
        files: dict[str, str] | None = None,
        images: dict[str, bytes] | None = None,
    ) -> str:
        requirement = self._next_id(project)
        created_at = datetime.now(UTC).isoformat()
        folder = rq_dir(Path(project.workspace), requirement)
        folder.mkdir(parents=True)
        for name, text in (files or {}).items():
            (folder / name).write_text(text)
        save_images(folder, body, images or {})
        self._write_request(folder, requirement, created_at, body, source)
        self._repo.add(project.id, requirement, created_at)
        self._publisher.publish(project, requirement, "request")
        return requirement

    def _imported(self, project: Project, number: int) -> str | None:
        """The requirement already imported from issue `number`, or None."""
        for row in self._repo.list(project.id):
            source = self._source(project, row.id)
            if source is not None and source.number == number:
                return row.id
        return None

    def _source(self, project: Project, requirement: str) -> IssueSource | None:
        request = rq_dir(Path(project.workspace), requirement) / "request.md"
        return read_source(request.read_text()) if request.is_file() else None

    def update(self, project_name: str, requirement: str, data: RequirementIn) -> Requirement:
        project = self._project(project_name)
        _check_body(data.body)
        images = decode_images(data.images)
        with self._lock:
            row = self._editable(project, requirement)
            save_images(rq_dir(Path(project.workspace), requirement), data.body, images)
            self._write_request(
                rq_dir(Path(project.workspace), requirement),
                requirement,
                row.created_at,
                data.body,
                self._source(project, requirement),  # an edit keeps the issue it came from
            )
            self._publisher.publish(project, requirement, "request edited")
        self._changed(project, requirement)
        return self._summary(project, row)

    def delete(self, project_name: str, requirement: str) -> None:
        project = self._project(project_name)
        with self._lock:
            self._editable(project, requirement)
            shutil.rmtree(rq_dir(Path(project.workspace), requirement), ignore_errors=True)
            self._repo.delete(project.id, requirement)
            self._publisher.discard(project, requirement)
        self._changed(project, requirement)

    def cancel(self, project_name: str, requirement: str) -> None:
        """Cancel a requirement whose tickets are not built yet: their issues are closed with a note, the
        tickets and every file made for them and for the document go, and so does its review branch."""
        project = self._project(project_name)
        if self._cancel is None:
            raise Conflict("cancel_unavailable", "cancel is not set up")
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            reason = self._cancel.blocker(project, requirement, row.status)
            if reason is not None:
                raise Conflict("requirement_not_cancellable", reason)
            self._cancel.cancel(project, requirement)
            self._repo.delete(project.id, requirement)
            self._publisher.discard(project, requirement)
        self._changed(project, requirement)

    def _cancel_blocker(self, project: Project, row: RequirementRow) -> str | None:
        if row.archived_at is not None:
            return f"{row.id} is archived; restore it first"
        if self._cancel is None:
            return "cancel is not set up"
        return self._cancel.blocker(project, row.id, row.status)

    # ---------- reading ----------
    def summaries(self, project_name: str, archived: bool = False) -> list[Requirement]:
        """The project's requirements: the ones in work, or (`archived`) the archived ones."""
        project = self._project(project_name)
        self.settle(project)
        rows = [r for r in self._repo.list(project.id) if (r.archived_at is not None) == archived]
        return [self._summary(project, row) for row in rows]

    def get(self, project_name: str, requirement: str) -> RequirementDetail:
        project = self._project(project_name)
        self.settle(project)
        row = self._row(project, requirement)
        folder = rq_dir(Path(project.workspace), requirement)
        request = folder / "request.md"
        files = [
            RequirementFile(path=p.relative_to(folder).as_posix(), content=p.read_text())
            for p in sorted(folder.rglob("*"))
            if p.is_file() and p != request and p.parent.name != IMAGES
        ]
        runs = [
            SpecRun(run=self._runs.get(run.id), calls=self._runs.tool_calls(run.id))
            for run in self._runs.runs_for_requirement(project.id, requirement)
        ]
        record = self._publisher.record(project, requirement)
        if record is not None:
            self._reviews.refresh(project.repo(), record)
        summary = self._summary(project, row)
        body = _body(request.read_text()) if request.is_file() else ""
        guide = self._runs.latest_for_requirement(project.id, "guide", requirement)
        return RequirementDetail(
            **summary.model_dump(),
            body=body,
            files=files,
            runs=runs,
            guide=guide and self._runs.get(guide.id),
            revisable=self._not_revisable(project, row) is None,
            cancel_blocker=self._cancel_blocker(project, row) or "",
            source_change=None if row.archived_at else self._source_change(project, row),
            archive_blocker=self._archive_blocker(project, row) or "",
            tickets=self._tickets(project, requirement),
            images=saved_images(folder),
        )

    def image(self, project_name: str, requirement: str, name: str) -> Path:
        """A picture pasted into the request (404 when there is none by that name)."""
        project = self._project(project_name)
        self._row(project, requirement)
        path = image_file(rq_dir(Path(project.workspace), requirement), name)
        if path is None:
            raise NotFound("image_not_found", f"{requirement} has no image {name}")
        return path

    def _tickets(self, project: Project, requirement: str) -> list[RequirementTicket]:
        rows = json.loads(self._board.board_json(Path(project.workspace), project.name, "all"))
        return [
            RequirementTicket(id=str(t["id"]), title=str(t.get("title") or ""), status=str(t["status"]))
            for t in rows
            if t.get("requirement") == requirement
        ]

    # ---------- archive ----------
    def archive(self, project_name: str, requirement: str, close_on_host: bool) -> ArchiveResult:
        """Archive: the requirement and its tickets leave the board, the runner, MR checks and the inbox;
        nothing is deleted. With `close_on_host` its tickets' open issues and MRs are closed with a comment
        (reopened on restore), once it is archived and outside the lock. 409 requirement_not_archivable
        while a run of it is under way or an open ticket of another requirement depends on its tickets."""
        project = self._project(project_name)
        if self._archive is None:
            raise Conflict("archive_unavailable", "archive is not set up")
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            reason = self._archive.blocker(project, requirement, row.status)
            if reason is not None:
                raise Conflict("requirement_not_archivable", reason)
            ids = self._archive.take_off(project, requirement)
            at = datetime.now(UTC).isoformat(timespec="seconds")
            self._repo.set_archived(project.id, requirement, at)
        self._changed(project, requirement)
        if not close_on_host:
            return ArchiveResult()
        # Host calls outside the lock: two per issue and MR, slow on a big requirement, and nothing else may
        # wait on them. It is archived already, so nothing reopens what this closes meanwhile.
        result, record = self._archive.close_on_host(project, requirement, ids)
        self._repo.set_archived(project.id, requirement, at, record)
        return result

    def restore(self, project_name: str, requirement: str) -> ArchiveResult:
        """Restore an archived requirement: it and its tickets come back as they were (queued tickets are
        queued again by hand); the issues and MRs archiving closed are reopened with a comment."""
        project = self._project(project_name)
        if self._archive is None:
            raise Conflict("archive_unavailable", "archive is not set up")
        with self._lock:
            row = self._row(project, requirement)
            if row.archived_at is None:
                raise Conflict("requirement_not_archived", f"{requirement} is not archived")
            self._repo.set_archived(project.id, requirement, None)
            result = self._archive.restore(project, requirement, row.archived_closed)
        self._changed(project, requirement)
        return result

    def _archive_blocker(self, project: Project, row: RequirementRow) -> str | None:
        if row.archived_at is not None:
            return f"{row.id} is archived"
        if self._archive is None:
            return "archive is not set up"
        return self._archive.blocker(project, row.id, row.status)

    # ---------- its issue changed since import ----------
    def _issue_now(self, project: Project, source: IssueSource) -> tuple[str, str] | None:
        """The imported issue's request text and hash as the host has them now; None when the host cannot
        say (logged) or it is unchanged."""
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        try:
            found = self._host.get_issue(hp, source.number)
        except HostError as e:
            log.warning("issue #%s not checked for changes: %s", source.number, e)
            return None
        now = issue_hash(found)
        if not source.hash or now == source.hash:
            return None
        body = request_body(found)
        return (body + f"\n\n{started_note(source)}" if source.branch else body), now

    def _change_action(self, project: Project, row: RequirementRow) -> Literal["update", "revise", "none"]:
        if row.status in EDITABLE:
            return "update"
        return "revise" if self._not_revisable(project, row) is None else "none"

    def _source_change(self, project: Project, row: RequirementRow) -> SourceChange | None:
        source = self._source(project, row.id)
        now = self._issue_now(project, source) if source is not None else None
        if now is None:
            return None
        return SourceChange(text=now[0], action=self._change_action(project, row))

    def bring_in(self, project_name: str, requirement: str) -> Requirement:
        """Bring the imported issue's changes in: a new requirement's request.md is rewritten from it; a
        ticketed one whose tickets nobody started gets Revise tickets with the issue's new text. Once its
        tickets are under way the change is only shown (409 requirement_started)."""
        project = self._project(project_name)
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            source = self._source(project, requirement)
            now = self._issue_now(project, source) if source is not None else None
            if source is None or now is None:
                raise Conflict(
                    "issue_unchanged", f"{requirement}'s issue has not changed since it was brought in"
                )
            text, digest = now
            action = self._change_action(project, row)
            if action == "none":
                raise Conflict("requirement_started", f"work on {requirement}'s tickets has started")
            folder = rq_dir(Path(project.workspace), requirement)
            updated = source.model_copy(update={"hash": digest})
            if action == "revise":  # first: a refusal (spec busy) leaves the change to bring in later
                feedback = f"The issue changed since it was imported. It now reads:\n\n{text}"
                self.revise(project_name, requirement, feedback)
            request = (folder / "request.md").read_text()
            body = text if action == "update" else _body(request)
            self._write_request(folder, requirement, row.created_at, body, updated)
            self._publisher.publish(project, requirement, "issue changed")
        self._changed(project, requirement)
        return self._summary(project, self._row(project, requirement))

    # ---------- the production check guide ----------
    def guide_due(self, project: Project) -> str | None:
        """A done requirement with at least one ticket done, no check.md and no guide run yet: the runner
        writes its guide on its own (once; a failed run is retried only by Write guide)."""
        with self._lock:
            self.settle(project)
            done = [r.id for r in self._repo.list(project.id) if r.status == "done" and not r.archived_at]
            if not done:
                return None
            tickets = json.loads(self._board.board_json(Path(project.workspace), project.name))
            for requirement in done:
                if (rq_dir(Path(project.workspace), requirement) / GUIDE_FILE).is_file():
                    continue
                if self._runs.latest_for_requirement(project.id, "guide", requirement) is not None:
                    continue
                if any(t.get("requirement") == requirement and t.get("status") == "done" for t in tickets):
                    return requirement
            return None

    def start_guide(self, project_name: str, requirement: str) -> Run:
        """Write guide (again): a guide run on a done requirement; one at a time per requirement."""
        project = self._project(project_name)
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            if row.status != "done":
                raise Conflict(
                    "requirement_not_done", f"{requirement} is {row.status}: its tickets are not done"
                )
            latest = self._runs.latest_for_requirement(project.id, "guide", requirement)
            if latest is not None and latest.status in ("queued", "running"):
                raise Conflict("guide_running", f"a guide run is already writing {requirement}'s guide")
            run = self._runs.start(project.name, RunIn(agent="guide", requirement=requirement))
        self._changed(project, requirement)
        return run

    def tick(self, project_name: str, requirement: str, item: int, checked: bool) -> None:
        """Tick (or untick) checklist item `item` (0-based, in order) of check.md, in the file itself."""
        project = self._project(project_name)
        with self._lock:
            self._live(project, requirement)
            path = rq_dir(Path(project.workspace), requirement) / GUIDE_FILE
            if not path.is_file():
                raise NotFound("guide_not_found", f"{requirement} has no guide yet")
            text = path.read_text()
            boxes = list(CHECKBOX.finditer(text))
            if not 0 <= item < len(boxes):
                raise NotFound("item_not_found", f"{requirement}'s guide has no item {item}")
            box = boxes[item]
            mark = "x" if checked else " "
            path.write_text(text[: box.start(1)] + mark + text[box.end(1) :])
        self._changed(project, requirement)

    # ---------- the Create tickets button ----------
    def create_tickets(self, project_name: str, requirement: str) -> Run:
        project = self._project(project_name)
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            if row.status not in STARTABLE:
                raise Conflict("requirement_not_startable", f"{requirement} is {row.status}")
            return self._start_spec(project, requirement)

    def _start_spec(self, project: Project, requirement: str) -> Run:
        busy = [r.id for r in self._repo.list(project.id) if r.status == "specifying"]
        if busy:
            raise Conflict("spec_running", f"spec is already running on {busy[0]}")
        self._publisher.catch_up(project)  # merged MRs (context/ above all) must be there for spec
        self._repo.set_status(project.id, requirement, "specifying")
        run = self._runs.start(project.name, RunIn(agent="spec", requirement=requirement))
        self._changed(project, requirement)
        return run

    # ---------- Revise tickets ----------
    def revise(self, project_name: str, requirement: str, text: str) -> Run:
        """Feedback on a ticketed requirement whose tickets nobody started: spec runs again with it and
        may rewrite, add or drop tickets (the first ones are not kept)."""
        project = self._project(project_name)
        if not text.strip():
            raise Unprocessable("validation_error", "feedback must not be blank")
        with self._lock:
            self.settle(project)
            row = self._live(project, requirement)
            reason = self._not_revisable(project, row)
            if reason is not None:
                raise Conflict("requirement_not_revisable", reason)
            folder = rq_dir(Path(project.workspace), requirement)
            n = add_feedback(folder, text)
            keep_tickets(folder, n)
            self._publisher.publish(project, requirement, f"feedback {n}")
            return self._start_spec(project, requirement)

    def _not_revisable(self, project: Project, row: RequirementRow) -> str | None:
        """Why its tickets can no longer be revised, or None: ticketed, every ticket todo and none queued."""
        if row.status != "ticketed":
            return f"{row.id} is {row.status}; only a ticketed requirement is revised"
        tickets = json.loads(self._board.board_json(Path(project.workspace), project.name))
        queued = self._queue.list(project.id)
        for ticket in tickets:
            if ticket.get("requirement") != row.id:
                continue
            if ticket.get("status") != "todo":
                return f"{ticket['id']} is {ticket.get('status')}: work on the tickets has started"
            if ticket["id"] in queued:
                return f"{ticket['id']} is queued to plan: work on the tickets has started"
        return None

    # ---------- review of its files ----------
    def push(self, project_name: str, requirement: str) -> Requirement:
        """Push again: the document's files to its branch after a failed push."""
        project = self._project(project_name)
        with self._lock:
            row = self._live(project, requirement)
            record = self._publisher.publish(project, requirement, "files")
            if record is not None and record.error is not None:
                raise ExternalError("git_failed", f"push failed: {record.error}")
        return self._summary(project, row)

    def open_mr(self, project_name: str, requirement: str) -> Requirement:
        """The Create MR button: the document's branch into the default branch."""
        project = self._project(project_name)
        with self._lock:
            row = self._live(project, requirement)
            record = self._publisher.record(project, requirement)
            if record is None or record.state == "merged":
                raise Conflict("nothing_to_review", f"{requirement} has no files waiting for review")
            if record.error is not None:
                raise Conflict("branch_not_pushed", f"{record.branch} is not pushed; push again first")
            summary = self._summary(project, row)
            self._reviews.open_mr(project.repo(), record, f"{requirement}: {summary.title}")
        return self._summary(project, row)

    # ---------- questions in the inbox ----------
    def inbox_questions(self) -> list[InboxItem]:
        items: list[InboxItem] = []
        for project in self._projects.list_all():
            for row in self._repo.list(project.id):
                if row.status != "questions" or row.archived_at:
                    continue
                path = rq_dir(Path(project.workspace), row.id) / "questions.md"
                items += [
                    InboxItem(
                        id=f"q.{project.name}.{row.id}.{q.id}",
                        project=project.name,
                        requirement=row.id,
                        question=q.id,
                        kind="question",
                        reason=q.text or q.id,
                        detail=q.detail or None,
                        created_at=row.created_at,
                    )
                    for q in open_questions(path)
                ]
        return items

    def is_question_item(self, item_id: str) -> bool:
        return ITEM.match(item_id) is not None

    def answer_item(self, item_id: str, text: str) -> Run | None:
        """Write the answer; when it was the document's last open question, spec resumes on it."""
        match = ITEM.match(item_id)
        if match is None:
            raise NotFound("hold_not_found", f"item {item_id} not found")
        project_name, requirement, question = match.groups()
        project = self._project(project_name)
        with self._lock:
            row = self._live(project, requirement)
            path = rq_dir(Path(project.workspace), requirement) / "questions.md"
            if row.status != "questions" or not answer(path, question, " ".join(text.split()), "inbox"):
                raise Conflict("hold_cleared", f"{question} of {requirement} is not open")
            self._publisher.publish(project, requirement, f"answer {question}")
            self._changed(project, requirement)
            if open_questions(path):
                return None
            return self._start_spec(project, requirement)

    # ---------- status ----------
    def settle(self, project: Project) -> None:
        """Move requirement statuses forward from what the spec runs and the board say."""
        with self._lock:
            rows = [r for r in self._repo.list(project.id) if r.archived_at is None]
            tickets: list[dict[str, object]] | None = None
            for row in rows:
                if row.status == "specifying":
                    self._settle_spec(project, row)
                    row = self._row(project, row.id)  # ticketed now: its tickets may already be finished
                if row.status == "ticketed":
                    if tickets is None:
                        tickets = json.loads(self._board.board_json(Path(project.workspace), project.name))
                    mine = [t for t in tickets if t.get("requirement") == row.id]
                    if mine and all(t.get("status") in FINISHED for t in mine):
                        self._set(project, row.id, "done")

    def _settle_spec(self, project: Project, row: RequirementRow) -> None:
        run = self._runs.latest_for_requirement(project.id, "spec", row.id)
        if run is None:
            self._set(project, row.id, "failed", "no spec run found")
            return
        if run.status in ("queued", "running"):
            return
        if run.status != "succeeded":
            self._set(project, row.id, "failed", run.error or f"spec run {run.status}")
            return
        workspace = Path(project.workspace)
        folder = rq_dir(workspace, row.id)
        self._take_title(project, row.id, folder)
        self._publisher.publish(project, row.id, "spec")
        if open_questions(folder / "questions.md"):
            self._set(project, row.id, "questions")
        elif not (folder / "map.yaml").is_file():
            self._set(project, row.id, "failed", "spec finished without questions or a map.yaml")
        elif (failure := self._board.map_check(workspace, project.name)) is not None:
            self._set(project, row.id, "failed", f"map-check: {failure}")
        else:
            tickets = json.loads(self._board.board_json(workspace, project.name))
            prune_briefs(folder, {str(t["id"]) for t in tickets if t.get("requirement") == row.id})
            self._mark_continuing(project, row.id, tickets)
            self._set(project, row.id, "ticketed")

    def _mark_continuing(self, project: Project, requirement: str, tickets: list[dict[str, object]]) -> None:
        """The ticket that continues the branch already started on the imported issue: the one spec marked
        `continues: <that branch>` (another branch name is ignored: only the issue's own branch is taken),
        else the requirement's only ticket. At most one."""
        source = self._source(project, requirement)
        if source is None or not source.branch:
            return
        mine = [str(t["id"]) for t in tickets if t.get("requirement") == requirement]
        marked = [
            str(t["id"])
            for t in tickets
            if t.get("requirement") == requirement and t.get("continues") == source.branch
        ]
        chosen = marked[:1] or (mine if len(mine) == 1 else [])
        found = {t: ContinuedBranch(source.branch, source.pr) for t in chosen}
        self._branches.set_for_requirement(project.id, requirement, found)

    def _take_title(self, project: Project, requirement: str, folder: Path) -> None:
        reqs = folder / "reqs.md"
        match = TITLE.search(reqs.read_text()) if reqs.is_file() else None
        if match is not None:
            self._repo.set_title(project.id, requirement, match.group(1).strip()[:120])

    def _set(self, project: Project, requirement: str, status: str, error: str | None = None) -> None:
        self._repo.set_status(project.id, requirement, status, error)
        self._changed(project, requirement)

    # ---------- helpers ----------
    def _project(self, name: str) -> Project:
        project = self._projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project

    def _row(self, project: Project, requirement: str) -> RequirementRow:
        row = self._repo.get(project.id, requirement) if RQ_ID.match(requirement) else None
        if row is None:
            raise NotFound("requirement_not_found", f"requirement {requirement} not found")
        return row

    def _live(self, project: Project, requirement: str) -> RequirementRow:
        """The requirement, unless it is archived (409 requirement_archived: restore it first)."""
        row = self._row(project, requirement)
        if row.archived_at is not None:
            raise Conflict("requirement_archived", f"{requirement} is archived; restore it first")
        return row

    def _editable(self, project: Project, requirement: str) -> RequirementRow:
        row = self._live(project, requirement)
        if row.status not in EDITABLE:
            raise Conflict("requirement_frozen", f"{requirement} is {row.status}; only new ones change")
        return row

    def _next_id(self, project: Project) -> str:
        folders = requirements_dir(Path(project.workspace)).glob("RQ-*")
        numbers = [int(p.name[3:]) for p in folders if RQ_ID.match(p.name)]
        numbers += [int(row.id[3:]) for row in self._repo.list(project.id)]
        return f"RQ-{max(numbers, default=0) + 1}"

    def _write_request(
        self, folder: Path, requirement: str, created_at: str, body: str, source: IssueSource | None = None
    ) -> None:
        front = f"id: {requirement}\ncreated: {created_at}\n{source_lines(source)}"
        text = f"---\n{front}---\n{body.rstrip()}\n"
        (folder / "request.md").write_text(text)

    def _summary(self, project: Project, row: RequirementRow) -> Requirement:
        request = rq_dir(Path(project.workspace), row.id) / "request.md"
        text = request.read_text() if request.is_file() else ""
        title = row.title or (_first_line(_body(text)) if text else row.id)
        return Requirement(
            id=row.id,
            title=title,
            status=cast(RequirementStatus, row.status),
            error=row.error,
            created_at=row.created_at,
            review=review_of(self._publisher.record(project, row.id)),
            source=read_source(text),
            archived_at=row.archived_at,
        )

    def _changed(self, project: Project, requirement: str) -> None:
        self._events.publish("requirement.changed", project.id, {"requirement": requirement})
