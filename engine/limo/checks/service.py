"""QA and Docs, between a finished build and its push. The engine moves the ticket from what the agents left:

built → qa → docs → (first MR only: a person approves the proof) → review, where it is pushed.

A failed QA sends it back to Build with the findings; two in a row go to the resolver (blocked)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from limo.agents.models import Run
from limo.agents.proof_context import docs_report, qa_rel
from limo.agents.service import RunService
from limo.approvals.models import Approval
from limo.approvals.repo import ApprovalRepo
from limo.checks.evidence import (
    findings,
    read_docs,
    read_verdict,
    stop_servers,
    verdict_problems,
)
from limo.checks.models import DocsResult, QaProof, TicketProof
from limo.checks.repo import CheckRepo
from limo.common.errors import Conflict, NotFound
from limo.hosts.repo import MergeRequestRepo
from limo.projects.models import Project
from limo.projects.repo import ProjectRepo
from limo.runner.shipping import ShippingService
from limo.runner.tickets import TicketBoard, TicketRef
from limo.vcs.git import GitError, GitOps
from limo.vcs.worktrees import LINKED, TicketWorkspaces

log = logging.getLogger(__name__)

QA_TRIES = 2  # failed rounds in a row before the resolver looks


@dataclass(frozen=True)
class CheckDeps:
    repo: CheckRepo
    projects: ProjectRepo
    board: TicketBoard
    runs: RunService
    approvals: ApprovalRepo
    mrs: MergeRequestRepo
    shipping: ShippingService
    worktrees: TicketWorkspaces
    git: GitOps
    scripts_dir: Path


class CheckService:
    def __init__(self, deps: CheckDeps, qa_on: Callable[[], bool], docs_on: Callable[[], bool]) -> None:
        self._d = deps
        self._qa_on = qa_on
        self._docs_on = docs_on
        deps.runs.after_end("qa", self._qa_ended)
        deps.runs.after_success("qa", self._qa_done)
        deps.runs.after_success("docs", self._docs_done)

    # ---------- the runner's side ----------
    def admit(self, project: Project, ticket: str) -> bool:
        """A ticket about to be pushed: True when it may go. Else it was moved to the check it needs first
        (or back to Build, when its build left conflict markers)."""
        row = self._d.repo.get(project.id, ticket)
        if row.cleared or not (self._qa_on() or self._docs_on()):
            return True
        has_mr = self._d.mrs.open_for_ticket(project.id, ticket) is not None
        if has_mr and not self._d.shipping.has_local_work(project, ticket):
            return True  # a fix pass that only answered: nothing new to try
        if not self._d.shipping.commit_work(project, ticket):
            return False
        self._d.repo.save(project.id, ticket, replace(row, fix=None, docs=None))
        stage = "qa" if self._qa_on() else "docs"
        self._move(project, ticket, stage, "Build finished: " + _NEXT[stage])
        return False

    def pushed(self, project: Project, ticket: str) -> None:
        """The clearance is used up: the next change is checked again."""
        row = self._d.repo.get(project.id, ticket)
        if row.cleared:
            self._d.repo.save(project.id, ticket, replace(row, cleared=False))

    def skip_off(self, project: Project, ticket: str, status: str) -> bool:
        """The ticket waits for a check that was turned off meanwhile: it goes on. True when it moved."""
        if status == "qa" and not self._qa_on():
            self._after_qa(project, ticket, None, "QA is turned off")
        elif status == "docs" and not self._docs_on():
            self._finish(project, ticket, None, "Docs is turned off")
        else:
            return False
        return True

    def holds(self, project: Project, ticket: str) -> bool:
        """Its work waits for QA or Docs, or for the fix of what QA found: not to be pushed yet."""
        if self._d.repo.get(project.id, ticket).fix is not None:
            return True
        states, _ = self._d.board.read(Path(project.workspace), project.name)
        return any(s.id == ticket and s.status in _NEXT for s in states)

    def begin_docs(self, project: Project, ticket: str) -> None:
        """An earlier round's report must not pass for this run's."""
        docs_report(Path(project.workspace), ticket).unlink(missing_ok=True)

    def begin_qa(self, project: Project, ticket: str) -> int:
        """A new round with its own evidence folder; returns its number."""
        row = self._d.repo.get(project.id, ticket)
        self._d.repo.save(project.id, ticket, replace(row, round=row.round + 1))
        (Path(project.workspace) / qa_rel(ticket, f"round={row.round + 1}")).mkdir(
            parents=True, exist_ok=True
        )
        return row.round + 1

    def fix(self, project: Project, ticket: str) -> tuple[int, str] | None:
        """What Build must fix before the change is tried again: (the QA round it came from, the text)."""
        row = self._d.repo.get(project.id, ticket)
        return None if row.fix is None else (max(row.round, 1), row.fix)

    def drop_fix(self, project: Project, ticket: str) -> None:
        """The whole plan is built again (a re-plan, or from clean code): old findings no longer apply."""
        row = self._d.repo.get(project.id, ticket)
        if row.fix is not None:
            self._d.repo.save(project.id, ticket, replace(row, fix=None))

    # ---------- the person's side ----------
    def approved(self, project: Project, ticket: str) -> None:
        row = self._d.repo.get(project.id, ticket)
        self._d.repo.save(project.id, ticket, replace(row, cleared=True, fails=0))

    def send_back(self, project: Project, ticket: str, note: str) -> None:
        row = self._d.repo.get(project.id, ticket)
        fix = f"A person looked at the QA proof and sent the change back: {note}"
        self._d.repo.save(project.id, ticket, replace(row, fix=fix, fails=0))

    def again(self, project_name: str, ticket: str) -> str:
        """The same change is to be tried once more: its status for that. What Docs wrote is committed first
        (QA drops what is not) and stands, so Docs does not run again."""
        if not self._qa_on():
            raise Conflict("qa_off", "QA is turned off")
        return "qa" if self._d.shipping.commit_work(self._project(project_name), ticket) else "planned"

    def proof(self, project_name: str, ticket: str, only: int | None = None) -> TicketProof:
        """The newest QA round with a verdict (one may be under way), or round `only`; the last Docs."""
        project = self._project(project_name)
        row = self._d.repo.get(project.id, ticket)
        docs = None if row.docs is None else DocsResult.model_validate_json(row.docs)
        for k in range(row.round, 0, -1) if only is None else (only,):
            verdict = read_verdict(self._folder(project, ticket, k))
            if verdict is not None:
                return TicketProof(qa=QaProof(round=k, **verdict.model_dump()), docs=docs)
        return TicketProof(docs=docs)

    def evidence(self, project_name: str, ticket: str, k: int, name: str) -> Path:
        folder = self._folder(self._project(project_name), ticket, k).resolve()
        path = (folder / name).resolve()
        if path.parent != folder or not path.is_file():
            raise NotFound("evidence_not_found", f"no {name} in round {k} of {ticket}")
        return path

    # ---------- when a run ends (on its worker thread) ----------
    def _qa_ended(self, run: Run) -> None:
        """However it ended: no app it started stays up, and nothing the app wrote reaches the MR (Build's
        work was committed before)."""
        project = self._project(run.project)
        ticket = run.ticket or ""
        left = stop_servers(self._d.scripts_dir, self._run_folder(project, run))
        if left:
            log.info("%s: stopped what QA left running: %s", ticket, ", ".join(left))
        path = self._d.worktrees.path(project, ticket)
        if path.is_dir():
            self._d.git.reset_workspace(path, LINKED)

    def _qa_done(self, run: Run) -> str | None:
        project, ticket = self._project(run.project), run.ticket or ""
        folder = self._run_folder(project, run)
        wrong = verdict_problems(self._d.scripts_dir, folder)
        verdict = read_verdict(folder)
        if wrong or verdict is None:
            return f"qa result not usable: {'; '.join(wrong) or 'result.json does not match its format'}"
        row = self._d.repo.get(project.id, ticket)
        if verdict.result != "failed":
            self._d.repo.save(project.id, ticket, replace(row, fails=0, fix=None))
            said = "QA passed" if verdict.result == "passed" else "QA could not try it"
            self._after_qa(project, ticket, run, f"{said}: {_line(verdict.summary)}")
            return None
        fails = row.fails + 1
        fix = findings(verdict, qa_rel(ticket, run.args))
        self._d.repo.save(project.id, ticket, replace(row, fails=fails, fix=fix))
        why = f"QA failed ({fails} in a row): {_line(verdict.summary)}"
        self._move(project, ticket, "blocked" if fails >= QA_TRIES else "planned", why, run)
        return None

    def _docs_done(self, run: Run) -> str | None:
        project, ticket = self._project(run.project), run.ticket or ""
        path = self._d.worktrees.path(project, ticket)
        try:
            dirty = self._d.git.changed_files(path) if path.is_dir() else []
        except GitError as e:
            return f"docs changes not read: {e}"
        docs = read_docs(Path(project.workspace), ticket, [f for f in dirty if f.split("/")[0] not in LINKED])
        if docs is None:
            return f"docs report missing or without a result line: {docs_report(Path('.'), ticket)}"
        row = self._d.repo.get(project.id, ticket)
        self._d.repo.save(project.id, ticket, replace(row, docs=docs.model_dump_json()))
        said = (
            f"User guide updated ({len(docs.files)} file(s))"
            if docs.files
            else "User guide: nothing to change"
        )
        self._finish(project, ticket, run, said)
        return None

    def _after_qa(self, project: Project, ticket: str, run: Run | None, why: str) -> None:
        if self._docs_on() and self._d.repo.get(project.id, ticket).docs is None:
            self._move(project, ticket, "docs", f"{why}. {_NEXT['docs']}", run)
        else:
            self._finish(project, ticket, run, why)

    def _finish(self, project: Project, ticket: str, run: Run | None, why: str) -> None:
        """Every check is done: before the first MR a person approves the proof; later it goes out."""
        first = ticket not in self._d.mrs.latest_by_ticket(project.id)
        held = run or self._d.runs.latest_for_ticket(project.id, ticket)
        if first and self._qa_on() and held is not None:
            self._move(project, ticket, "awaiting_approval", f"{why}. You approve it before the MR", run)
            self._d.approvals.add(
                Approval(
                    run_id=held.id,
                    ticket=ticket,
                    stage="qa",
                    result_status="review",
                    created_at=datetime.now(UTC).isoformat(),
                    attempt=max(self._d.repo.get(project.id, ticket).round, 1),
                ),
                project.id,
            )
            return
        row = self._d.repo.get(project.id, ticket)
        self._d.repo.save(project.id, ticket, replace(row, cleared=True))
        self._d.shipping.mark_push(project.id, ticket)  # its open MR, if any, gets the work
        self._move(project, ticket, "review", why, run)

    # ---------- helpers ----------
    def _move(self, project: Project, ticket: str, status: str, why: str, run: Run | None = None) -> None:
        ref = TicketRef(Path(project.workspace), project.name, ticket)
        self._d.board.set_status(ref, status, why, None if run is None else run.id)

    def _folder(self, project: Project, ticket: str, k: int) -> Path:
        return Path(project.workspace) / qa_rel(ticket, f"round={k}")

    def _run_folder(self, project: Project, run: Run) -> Path:
        return Path(project.workspace) / qa_rel(run.ticket or "", run.args)

    def _project(self, name: str) -> Project:
        project = self._d.projects.get_by_name(name)
        if project is None:
            raise NotFound("project_not_found", f"project {name} not found")
        return project


_NEXT = {"qa": "QA tries the change", "docs": "Docs checks the user guide"}


def _line(text: str) -> str:
    one = " ".join(text.split())
    return one if len(one) <= 200 else one[:199] + "…"
