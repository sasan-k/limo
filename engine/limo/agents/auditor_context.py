"""What an auditor run starts with: the rules-based token audit of one ticket or requirement
(`work/audits/<scope>/digest.md`, written by limo.audit.service just before the run). It may read that
folder (each run's turns, the agents' prompts), plans, reports and requirement files, and writes only the
folder's `report.md`."""

from pathlib import Path

from limo.agents.preload import Preload, preload_task, read_preloads
from limo.agents.tools import AccessScope
from limo.audit.digest import DIGEST_FILE, REPORT_FILE, audit_rel
from limo.requirements.paths import WORK


def auditor_scope(scope: str) -> AccessScope:
    folder = audit_rel(scope)
    return AccessScope(
        read=(f"{folder}/", f"{WORK}/plans/", f"{WORK}/reports/", f"{WORK}/requirements/", "context/"),
        write=(f"{folder}/{REPORT_FILE}",),
        commands=(),
    )


def auditor_preloads(workspace: Path, scope: str) -> list[Preload]:
    return read_preloads(workspace, [f"{audit_rel(scope)}/{DIGEST_FILE}"])


def auditor_task(scope: str, preloads: list[Preload]) -> str:
    folder = audit_rel(scope)
    header = f"audit={scope}\nfolder: {folder}/ (runs/, skills/)\nwrite: {folder}/{REPORT_FILE}"
    return preload_task(header, preloads)
