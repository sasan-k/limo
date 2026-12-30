"""Reads what a QA round and a Docs run left on disk."""

import importlib.util
import re
from functools import cache
from pathlib import Path
from types import ModuleType

from limo.agents.proof_context import docs_report
from limo.checks.models import DocsResult, QaVerdict

# What the page may open; scripts, logs and anything a browser would run are never served
MEDIA = {".json": "application/json", ".png": "image/png", ".webm": "video/webm"}
FILE_NAME = r"^[a-z0-9][a-z0-9-]*\.(?:json|png|webm)$"
_RESULT = re.compile(r"^result:\s*(updated|none)\s*$", re.M)


@cache
def _qa_script(path: Path) -> ModuleType:
    """scripts/qa.py: the agent checks its verdict with the same rules (`qa check`)."""
    spec = importlib.util.spec_from_file_location("limo_qa_script", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"no module at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verdict_problems(scripts_dir: Path, folder: Path) -> list[str]:
    return list(_qa_script(scripts_dir / "qa.py").problems(folder))


def stop_servers(scripts_dir: Path, folder: Path) -> list[str]:
    """Stop the apps a QA round started and did not stop itself."""
    return list(_qa_script(scripts_dir / "qa.py").stop_servers(folder)) if folder.is_dir() else []


def read_verdict(folder: Path) -> QaVerdict | None:
    file = folder / "result.json"
    try:
        return QaVerdict.model_validate_json(file.read_text()) if file.is_file() else None
    except ValueError:
        return None


def read_docs(workspace: Path, ticket: str, files: list[str]) -> DocsResult | None:
    """The Docs report: a `result:` line, then its summary. `files`: what it really changed."""
    path = docs_report(workspace, ticket)
    text = path.read_text() if path.is_file() else ""
    if _RESULT.search(text) is None:
        return None
    summary = _RESULT.sub("", text, count=1).strip()
    return DocsResult(result="updated" if files else "none", summary=summary, files=files)


def findings(verdict: QaVerdict, folder: str) -> str:
    """What Build must fix: each failed check with what was seen and the files that show it."""
    lines = [f"QA used the change and it does not work: {verdict.summary}"]
    for check in verdict.checks:
        if check.result == "failed":
            at = f" ({check.scenario})" if check.scenario else ""
            files = ", ".join(f"{folder}/{e}" for e in check.evidence)
            lines.append(f"- {check.title}{at}: {check.note} · evidence: {files}")
    return "\n".join(lines)
