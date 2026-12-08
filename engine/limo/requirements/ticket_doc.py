"""A ticket's full description, built from the spec files on disk: the requirement document it comes from,
the REQs its scenarios cover, the scenarios, the NFRs and answered questions that touch it, and its plan.
This is the issue body on the repo host (the ticket map itself holds only ids)."""

import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

from limo.requirements.paths import plan_rel, rq_dir

SC_TAG = re.compile(r"@(SC-\d+)\b")
REQ_TAG = re.compile(r"@(REQ-\d+)\b")
SCENARIO_LINE = re.compile(r"Scenario( Outline)?:")
REQ_LINE = re.compile(r"^- (REQ-\d+) \[(\w)\] (.*?)(?: — src: .*)?$")
QUESTION = re.compile(r"^## (Q-\d+) \[(\w+)\] (.*)$")


@dataclass(frozen=True)
class TicketMeta:
    id: str
    title: str
    requirement: str
    scope: tuple[str, ...] = ()
    scenarios: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()


def ticket_meta(row: dict[str, object]) -> TicketMeta:
    """A ticket of the board's JSON (one row of `fx board`) as TicketMeta."""

    def ids(key: str) -> tuple[str, ...]:
        value = row.get(key)
        return tuple(str(v) for v in value) if isinstance(value, list) else ()

    return TicketMeta(
        id=str(row["id"]),
        title=str(row.get("title") or ""),
        requirement=str(row.get("requirement") or ""),
        scope=ids("scope"),
        scenarios=ids("scenarios"),
        depends_on=ids("depends_on"),
    )


def scenario_blocks(feature: str) -> dict[str, str]:
    """Each @SC-n scenario of a .feature file (tags, title and steps), keyed by its SC id."""
    chunks: list[list[str]] = []
    prev_tag = False
    for line in feature.splitlines():
        s = line.strip()
        if not s:
            if chunks:
                chunks[-1].append(line)
            continue
        is_tag = s.startswith("@")
        if (is_tag and not prev_tag) or (SCENARIO_LINE.match(s) and not prev_tag) or not chunks:
            chunks.append([])
        chunks[-1].append(line)
        prev_tag = is_tag
    blocks: dict[str, str] = {}
    for chunk in chunks:
        tags = [m.group(1) for line in chunk if line.strip().startswith("@") for m in SC_TAG.finditer(line)]
        if len(tags) == 1:
            blocks[tags[0]] = textwrap.dedent("\n".join(chunk)).strip()
    return blocks


def rq_blocks(workspace: Path, requirement: str) -> dict[str, str]:
    """Every scenario block of one requirement document, keyed by SC id."""
    blocks: dict[str, str] = {}
    for feature in sorted((rq_dir(workspace, requirement) / "scenarios").glob("*.feature")):
        blocks.update(scenario_blocks(feature.read_text(errors="ignore")))
    return blocks


def _read(path: Path) -> str:
    return path.read_text(errors="ignore") if path.is_file() else ""


def _mentions(text: str, ids: set[str]) -> bool:
    return any(re.search(rf"\b{re.escape(i)}\b", text) for i in ids)


def _reqs(text: str) -> tuple[str, dict[str, str]]:
    """The document's title (its first heading) and each REQ line by id."""
    lines = text.splitlines()
    title = lines[0].lstrip("# ").strip() if lines and lines[0].startswith("#") else ""
    reqs: dict[str, str] = {}
    for line in lines:
        m = REQ_LINE.match(line.strip())
        if m:
            reqs[m.group(1)] = f"**{m.group(1)}** [{m.group(2)}] {m.group(3).strip()}"
    return title, reqs


def _nfrs(text: str, reqs: set[str]) -> list[str]:
    """The nfr.md rows whose From column names one of `reqs`: '**NFR-n** (category) statement — target: …'."""
    out: list[str] = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or not cells[0].startswith("NFR-") or not _mentions(cells[1], reqs):
            continue
        out.append(f"- **{cells[0]}** ({cells[2]}) {cells[3]} — target: {cells[4]}")
    return out


def _questions(text: str, ids: set[str]) -> list[str]:
    """Answered questions that come from or block one of `ids`: '**Q-n** question → answer'."""
    out: list[str] = []
    sections = re.split(r"(?m)^(?=## Q-\d+ )", text)
    for section in sections:
        lines = section.strip().splitlines()
        head = QUESTION.match(lines[0]) if lines else None
        if head is None or head.group(2) != "answered":
            continue
        fields = {
            k.strip(): v.strip()
            for line in lines[1:]
            if line.startswith("- ") and ":" in line
            for k, v in [line[2:].split(":", 1)]
        }
        if not _mentions(" ".join((fields.get("from", ""), fields.get("blocks", ""))), ids):
            continue
        out.append(f"- **{head.group(1)}** {head.group(3)} → {fields.get('answer', '').strip()}")
    return out


def ticket_spec(workspace: Path, ticket: TicketMeta, issues: dict[str, int]) -> str:
    """Where the ticket comes from and what binds it, as markdown: its requirement document, scope and
    dependencies (`issues` maps ticket ids to issue numbers, for links), the REQs its scenarios cover, the
    NFRs from those REQs and the answered questions that touch it."""
    folder = rq_dir(workspace, ticket.requirement)
    doc_title, reqs = _reqs(_read(folder / "reqs.md"))
    blocks = rq_blocks(workspace, ticket.requirement)
    req_ids = {m.group(1) for sc in ticket.scenarios for m in REQ_TAG.finditer(blocks.get(sc, ""))}

    head = [f"**Requirement:** {doc_title or ticket.requirement}"]
    if ticket.scope:
        head.append(f"**Scope:** {', '.join(ticket.scope)}")
    if ticket.depends_on:
        deps = [f"{d} (#{issues[d]})" if d in issues else d for d in ticket.depends_on]
        head.append(f"**Depends on:** {', '.join(deps)}")
    parts = ["  \n".join(head)]
    listed = [reqs[r] for r in sorted(req_ids, key=lambda r: int(r.split("-")[1])) if r in reqs]
    if listed:
        parts.append("## Requirements\n" + "\n".join(f"- {r}" for r in listed))
    nfrs = _nfrs(_read(folder / "nfr.md"), req_ids)
    if nfrs:
        parts.append("## Non-functional\n" + "\n".join(nfrs))
    answered = _questions(_read(folder / "questions.md"), {ticket.id, *ticket.scenarios, *req_ids})
    if answered:
        parts.append("## Decisions\n" + "\n".join(answered))
    return "\n\n".join(parts)


def ticket_brief(workspace: Path, ticket: TicketMeta) -> str | None:
    """Spec's plain-words brief (tickets/TKT-n.md): what changes and what one sees after, with examples."""
    path = rq_dir(workspace, ticket.requirement) / "tickets" / f"{ticket.id}.md"
    text = _read(path).strip()
    return text or None


def ticket_body(workspace: Path, ticket: TicketMeta, issues: dict[str, int]) -> str:
    """The issue description: the brief, the spec, then the scenarios' Gherkin and the plan (folded)."""
    brief = ticket_brief(workspace, ticket)
    parts = [brief] if brief else []
    parts.append(ticket_spec(workspace, ticket, issues))
    blocks = rq_blocks(workspace, ticket.requirement)
    scenarios = [blocks[sc] for sc in ticket.scenarios if sc in blocks]
    if scenarios:
        parts.append("## Scenarios\n" + "\n\n".join(f"```gherkin\n{s}\n```" for s in scenarios))
    plan = _read(workspace / plan_rel(ticket.id)).strip()
    if plan:
        parts.append(f"## Plan\n<details><summary>Implementation plan</summary>\n\n{plan}\n\n</details>")
    return "\n\n".join(parts) + "\n"
