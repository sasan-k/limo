"""A requirement document's files go to review on their own branch (`limo/RQ-n`), never to the default
branch: pushed after each step that writes them (intake, edit, spec, an answer); its MR is opened from the
Plan page."""

import logging
from pathlib import Path

from limo.artifacts.repo import ArtifactBranch, ArtifactBranchRepo
from limo.projects.models import Project
from limo.requirements.paths import WORK, rq_dir
from limo.vcs.git import GitError, GitOps, Publication

GLOSSARY = "context/glossary.md"  # spec adds the document's terms there

log = logging.getLogger(__name__)


def requirement_branch(requirement: str) -> str:
    return f"limo/{requirement}"


class RequirementPublisher:
    def __init__(self, git: GitOps, branches: ArtifactBranchRepo) -> None:
        self._git = git
        self._branches = branches

    def record(self, project: Project, requirement: str) -> ArtifactBranch | None:
        return self._branches.latest(project.id, project.name, requirement)

    def publish(self, project: Project, requirement: str, message: str) -> ArtifactBranch | None:
        """Push the document's folder (and the glossary) to its branch. A failure is kept on the record, so
        the page shows it and Push again retries; it never fails the step that wrote the files."""
        workspace = Path(project.workspace)
        folder = f"{WORK}/requirements/{requirement}"
        files = {
            p.relative_to(workspace).as_posix(): p for p in sorted(rq_dir(workspace, requirement).rglob("*"))
        }
        files = {rel: p for rel, p in files.items() if p.is_file()}
        if (workspace / GLOSSARY).is_file():
            files[GLOSSARY] = workspace / GLOSSARY
        record = self.record(project, requirement)
        branch = requirement_branch(requirement)
        try:
            publication = Publication(
                branch, project.default_branch, files, folder, f"{requirement}: {message}"
            )
            changed = self._git.publish(workspace, publication)
        except GitError as e:
            log.warning("%s: push to %s failed: %s", requirement, branch, e)
            record = self._open(project, requirement, record)
            self._branches.set_pushed(record.id, str(e))
            return self.record(project, requirement)
        if not changed and (record is None or record.pushed_at is not None):
            return record  # nothing new: the branch (or the default branch) already has these files
        record = self._open(project, requirement, record)
        self._branches.set_pushed(record.id, None)
        return self.record(project, requirement)

    def _open(self, project: Project, requirement: str, record: ArtifactBranch | None) -> ArtifactBranch:
        """The open review to push to: a merged or closed one ended, so new changes start another."""
        if record is not None and record.state == "open":
            return record
        return self._branches.add(project.id, project.name, requirement, requirement_branch(requirement))

    def catch_up(self, project: Project) -> None:
        """Bring the project's clone up to origin's default branch before spec reads it, so merged MRs (the
        architecture snapshot's context/, earlier documents) are there. Fast-forward only, and only on a clean
        default branch; otherwise (or offline) spec reads the clone as it is."""
        workspace = Path(project.workspace)
        try:
            self._git.fetch(workspace)
            if self._git.current_branch(workspace) != project.default_branch:
                return
            if self._git.changed_tracked(workspace):
                log.warning("%s: clone has local changes; not updated before spec", project.name)
                return
            if not self._git.fast_forward(workspace, project.default_branch):
                log.warning("%s: clone has diverged from origin; not updated before spec", project.name)
        except GitError as e:
            log.warning("%s: clone not updated before spec: %s", project.name, e)

    def discard(self, project: Project, requirement: str) -> None:
        """A deleted document: its branch goes from origin and its review records go."""
        try:
            self._git.fetch(Path(project.workspace))
            self._git.delete_remote_branch(Path(project.workspace), requirement_branch(requirement))
        except GitError as e:
            log.warning("%s: branch not deleted: %s", requirement, e)
        self._branches.delete_subject(project.id, requirement)
