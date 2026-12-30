#!/usr/bin/env python3
"""Factory helper: deterministic checks and status flips. Stdlib only.

usage (<work> is the project's work/ dir; requirement documents live in <work>/requirements/RQ-n/):
  fx.py map-check   <work>                         validate every map.yaml + scenarios, print build order and ready tickets
  fx.py trace-check <work> [TKT-n] [--repo DIR]
                                                   REQ→SC coverage; with ticket: plan tests cover scenarios + full operation matrix (+ FT ids in code)
  fx.py status      <work> [TKT-n]                 print status + tries per ticket
  fx.py set         <work> TKT-n key=value…        set status / build_tries / plan_tries (inc: key=+1)
  fx.py ready       <work>                         list tickets ready to plan (status todo, deps done)
  fx.py tickets     <work>                         print id<TAB>title<TAB>RQ-n per ticket
  fx.py board       <work>                         print tickets (map + state) as a JSON array
  fx.py retitle     <work> TKT-n <title>           rewrite that ticket's title in its map.yaml
  fx.py next-ids    <work>                         print the next free RQ, REQ, SC, TKT, Q and NFR numbers
  fx.py adr         <context dir> ADR-n <status>   flip the status line of an ADR record
  fx.py next-adr    <work> <adr dir> TKT-n [--repo NAME]
                                                   reserve and print the next ADR number of that repo: above every
                                                   ADR in <adr dir> (main), pending in <work>/adr/, and every number
                                                   reserved before (tickets not merged yet), so tickets never share one
A ticket Plan split across repos has parts: `part_of: TKT-n` (a part may have no scenarios of its own).
IDs are unique across the whole project. Each RQ-n/ holds request.md, reqs.md, scenarios/*.feature,
nfr.md, questions.md and map.yaml; plans are <work>/plans/TKT-n.md. Ticket definitions live in the
map.yaml files; status + tries live in SQLite at $FX_DB (default <project>/.factory/state.db), keyed by
$FX_SCOPE (the project). Tickets missing from the DB start as todo, 0, 0.
Tickets of an archived requirement (Limo's requirements.archived_at) are hidden from status, ready, tickets,
board and set; $FX_ARCHIVED=all shows them too, =only shows only them. map-check and next-ids see every one.
Exit code 0 = ok, 1 = check failed, 2 = usage/parse error.
"""
import json, os, re, sqlite3, sys
from pathlib import Path
from datetime import datetime, timezone

STATUSES = {"todo", "planned", "built", "verified", "qa", "docs", "review", "done", "blocked", "abandoned",
            "awaiting_approval"}
ADR_STATUSES = {"proposed", "accepted", "rejected"}
KEYS = ["id", "title", "scope", "scenarios", "depends_on", "part_of", "continues"]
STATE_KEYS = ["status", "build_tries", "plan_tries"]
LIST_KEYS = {"scope", "scenarios", "depends_on"}
INT_KEYS = {"build_tries", "plan_tries"}
SOFT_MAX_SCENARIOS = 6  # a guideline: map-check warns past it, never fails


def die(msg, code=2):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------- map.yaml (strict subset) ----------
def parse_value(key, raw):
    raw = raw.strip()
    if key in LIST_KEYS:
        if not (raw.startswith("[") and raw.endswith("]")):
            die(f"map.yaml: {key} must be [a, b]")
        return [x.strip() for x in raw[1:-1].split(",") if x.strip()]
    return raw


def imported_rqs(work):
    """Requirement documents imported from an issue (request.md names `source_issue:`)."""
    found = set()
    for d in rq_dirs(work):
        request = d / "request.md"
        if request.is_file() and re.search(r"^source_issue: \d+$", request.read_text(), re.M):
            found.add(d.name)
    return found


def rq_dirs(work):
    """Requirement document dirs, in RQ number order."""
    root = Path(work) / "requirements"
    dirs = [d for d in root.glob("RQ-*") if d.is_dir() and re.fullmatch(r"RQ-\d+", d.name)] if root.is_dir() else []
    return sorted(dirs, key=lambda d: int(d.name[3:]))


def load_map(work):
    """Every ticket of every RQ-n/map.yaml, each tagged with its requirement."""
    tickets = []
    for d in rq_dirs(work):
        if (d / "map.yaml").exists():
            for t in load_rq_map(d / "map.yaml"):
                t["requirement"] = d.name
                tickets.append(t)
    return tickets


def load_rq_map(path):
    tickets, cur = [], None
    for n, line in enumerate(path.read_text().splitlines(), 1):
        s = line.split(" #")[0].rstrip() if not line.lstrip().startswith("#") else ""
        if not s.strip():
            continue
        if s.startswith("requirement:"):
            continue
        elif s.strip() == "tickets:":
            continue
        elif s.lstrip().startswith("- id:"):
            cur = {"id": s.split(":", 1)[1].strip()}
            tickets.append(cur)
        elif cur is not None and ":" in s:
            k, v = s.strip().split(":", 1)
            if k not in KEYS:
                die(f"{path}:{n}: unknown key '{k}'")
            cur[k] = parse_value(k, v)
        else:
            die(f"{path}:{n}: cannot parse '{line}'")
    for t in tickets:
        for k in KEYS:
            t.setdefault(k, [] if k in LIST_KEYS else "")
    return tickets


# ---------- ticket state (SQLite) ----------
def db(work):
    path = Path(os.environ.get("FX_DB") or Path(work).resolve().parent / ".factory" / "state.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE IF NOT EXISTS tickets (scope TEXT, id TEXT, status TEXT NOT NULL,
        build_tries INTEGER NOT NULL, plan_tries INTEGER NOT NULL, PRIMARY KEY (scope, id))""")
    if "feature" in [c[1] for c in con.execute("PRAGMA table_info(tickets)")]:
        con.execute("ALTER TABLE tickets RENAME COLUMN feature TO scope")  # pre-RQ databases
    con.execute("""CREATE TABLE IF NOT EXISTS ticket_moves (scope TEXT NOT NULL, id TEXT NOT NULL,
        at TEXT NOT NULL, from_status TEXT NOT NULL, to_status TEXT NOT NULL, by TEXT NOT NULL,
        run_id TEXT, reason TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS adr_ids (scope TEXT NOT NULL, repo TEXT NOT NULL,
        n INTEGER NOT NULL, ticket TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (scope, repo, n))""")
    return con


def archived_rqs(work):
    """Requirement documents of this scope Limo archived (none in a database without Limo's tables)."""
    scope = os.environ.get("FX_SCOPE", "")
    con = db(work)
    try:
        rows = con.execute("SELECT r.id FROM requirements r JOIN projects p ON p.id = r.project_id"
                           " WHERE p.name = ? AND r.archived_at IS NOT NULL", (scope,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        con.close()
    return {r[0] for r in rows}


def shown(work, tickets):
    """The tickets $FX_ARCHIVED asks for: not archived (default), all, or only archived."""
    mode = os.environ.get("FX_ARCHIVED", "")
    if mode == "all":
        return tickets
    hidden = archived_rqs(work)
    return [t for t in tickets if (t["requirement"] in hidden) == (mode == "only")]


def load_tickets(work, every=False):
    """map.yaml definitions merged with DB state; archived requirements' tickets only with `every` or as
    $FX_ARCHIVED asks."""
    everything = load_map(work)
    tickets = everything if every else shown(work, everything)
    scope = os.environ.get("FX_SCOPE", "")
    with db(work) as con:
        for t in tickets:
            con.execute("INSERT OR IGNORE INTO tickets VALUES (?, ?, 'todo', 0, 0)", (scope, t["id"]))
            row = con.execute("SELECT status, build_tries, plan_tries FROM tickets WHERE scope=? AND id=?",
                              (scope, t["id"])).fetchone()
            t.update(zip(STATE_KEYS, row))
        ids = {t["id"] for t in tickets}
        done = {r[0] for r in con.execute("SELECT id FROM tickets WHERE scope=? AND status='done'", (scope,))}
    met = {t["id"] for t in everything if t["id"] not in ids and t["id"] in done}
    for t in tickets:  # a done ticket of an archived requirement is a met dependency, not an unknown one
        t["depends_on"] = [d for d in t["depends_on"] if d not in met]
    return scope, tickets


# ---------- scenarios / reqs ----------
def scenario_files(work):
    return [f for d in rq_dirs(work) for f in sorted((d / "scenarios").glob("*.feature"))]


def load_scenarios(work):
    """Return {SC-id: {"reqs": [...], "file": str, "requirement": RQ-n}}; errors list."""
    scs, errs = {}, []
    for f in scenario_files(work):
        tags = []
        for n, line in enumerate(f.read_text().splitlines(), 1):
            s = line.strip()
            if s.startswith("@"):
                tags += s.split()
            elif re.match(r"Scenario( Outline)?:", s):
                sc = [t[1:] for t in tags if re.fullmatch(r"@SC-\d+", t)]
                rq = [t[1:] for t in tags if re.fullmatch(r"@REQ-\d+", t)]
                where = f"{f.parent.parent.name}/{f.name}:{n}"
                if len(sc) != 1:
                    errs.append(f"{where}: scenario needs exactly one @SC tag")
                elif sc[0] in scs:
                    errs.append(f"{where}: duplicate {sc[0]}")
                else:
                    if not rq:
                        errs.append(f"{where}: {sc[0]} has no @REQ tag")
                    scs[sc[0]] = {"reqs": rq, "file": where, "requirement": f.parent.parent.name}
                tags = []
            elif s and not s.startswith("#"):
                tags = []
    return scs, errs


def load_reqs(work):
    reqs = {}
    for d in rq_dirs(work):
        p = d / "reqs.md"
        if p.exists():
            reqs.update(re.findall(r"^- (REQ-\d+) \[([FNQ]|removed)\]", p.read_text(), re.M))
    return reqs


def read_all(work, name):
    return "\n".join((d / name).read_text() for d in rq_dirs(work) if (d / name).exists())


def topo(tickets):
    ids = {t["id"] for t in tickets}
    deps = {t["id"]: [d for d in t["depends_on"] if d in ids] for t in tickets}
    order, state = [], {}

    def visit(i, path):
        if state.get(i) == 1:
            return f"cycle: {' → '.join(path + [i])}"
        if state.get(i) == 2:
            return None
        state[i] = 1
        for d in sorted(deps[i]):
            e = visit(d, path + [i])
            if e:
                return e
        state[i] = 2
        order.append(i)
        return None

    for t in tickets:
        e = visit(t["id"], [])
        if e:
            return None, e
    return order, None


# ---------- commands ----------
def cmd_map_check(work):
    _, tickets = load_tickets(work, every=True)
    scs, errs = load_scenarios(work)
    warns = []
    ids = [t["id"] for t in tickets]
    owner = {}
    imported = imported_rqs(work)  # an imported issue is one ticket, whatever its size
    for rq in sorted(imported):
        mine = [t["id"] for t in tickets if t["requirement"] == rq and not t["part_of"]]
        if len(mine) > 1:
            errs.append(f"{rq}: imported from an issue, so one ticket, not {len(mine)} ({', '.join(mine)})")
    for t in tickets:
        if ids.count(t["id"]) > 1:
            errs.append(f"{t['id']}: duplicate ticket id")
        if t["part_of"] and t["part_of"] not in ids:
            errs.append(f"{t['id']}: part of unknown {t['part_of']}")
        if not t["scenarios"] and not t["part_of"]:
            errs.append(f"{t['id']}: no scenarios")
        if len(t["scenarios"]) > SOFT_MAX_SCENARIOS and t["requirement"] not in imported:
            warns.append(f"{t['id']}: {len(t['scenarios'])} scenarios > {SOFT_MAX_SCENARIOS} (fine if they belong together)")
        for d in t["depends_on"]:
            if d not in ids:
                errs.append(f"{t['id']}: depends on unknown {d}")
        for sc in t["scenarios"]:
            if sc not in scs:
                errs.append(f"{t['id']}: unknown scenario {sc}")
            elif sc in owner:
                errs.append(f"{sc}: in both {owner[sc]} and {t['id']}")
            else:
                owner[sc] = t["id"]
    mapped = {d.name for d in rq_dirs(work) if (d / "map.yaml").exists()}
    for sc in sorted(scs, key=lambda x: int(x[3:])):
        if sc not in owner and scs[sc]["requirement"] in mapped:
            errs.append(f"{sc} ({scs[sc]['file']}): not in any ticket")
    order, cyc = topo(tickets)
    if cyc:
        errs.append(cyc)
    for w in warns:
        print(f"WARN {w}")
    for e in errs:
        print(f"FAIL {e}")
    if errs:
        sys.exit(1)
    print("OK map")
    print("order:", " ".join(order))
    cmd_ready(work)


def cmd_ready(work):
    _, tickets = load_tickets(work)
    done = {t["id"] for t in tickets if t["status"] == "done"}
    ready = [t["id"] for t in tickets if t["status"] == "todo" and set(t["depends_on"]) <= done]
    print("ready:", " ".join(ready) or "-")


def cmd_tickets(work):
    for t in shown(work, load_map(work)):
        print(f"{t['id']}\t{t['title']}\t{t['requirement']}")


def cmd_board(work):
    _, tickets = load_tickets(work)
    keys = ["id", "title", "requirement", "status", "scope", "scenarios", "depends_on", "part_of", "continues",
            "build_tries", "plan_tries"]
    print(json.dumps([{k: t.get(k, [] if k in LIST_KEYS else "") for k in keys} for t in tickets]))


def cmd_retitle(work, ticket, title):
    if not 1 <= len(title) <= 120 or "\n" in title:
        die("bad title")
    t = next((t for t in load_map(work) if t["id"] == ticket), None)
    if t is None:
        die(f"unknown ticket {ticket}")
    path = Path(work) / "requirements" / t["requirement"] / "map.yaml"
    lines = path.read_text().splitlines(keepends=True)
    start = next(i for i, l in enumerate(lines) if l.strip() == f"- id: {ticket}")
    idx = next((j for j in range(start + 1, len(lines)) if lines[j].startswith("    title:")), None)
    if idx is None:
        die(f"map.yaml: no title for {ticket}")
    lines[idx] = f"    title: {title}\n"
    path.write_text("".join(lines))


def cmd_trace_check(work, ticket=None, repo=None):
    reqs = load_reqs(work)
    scs, errs = load_scenarios(work)
    covered = {r for s in scs.values() for r in s["reqs"]}
    nfr = read_all(work, "nfr.md")
    qs = read_all(work, "questions.md")
    for sc, s in scs.items():
        for r in s["reqs"]:
            if r not in reqs:
                errs.append(f"{sc}: tags unknown {r}")
    for r, kind in sorted(reqs.items(), key=lambda x: int(x[0][4:])):
        if kind == "F" and r not in covered:
            errs.append(f"{r} [F]: no scenario")
        if kind == "N" and not re.search(rf"\b{r}\b", nfr):
            errs.append(f"{r} [N]: not in nfr.md")
        if kind == "Q" and not re.search(rf"\b{r}\b", qs):
            errs.append(f"{r} [Q]: not in questions.md")
    if ticket:
        t = next((t for t in load_map(work) if t["id"] == ticket), None)
        if not t:
            die(f"unknown ticket {ticket}")
        plan = Path(work) / "plans" / f"{ticket}.md"
        if not plan.exists():
            errs.append(f"{ticket}: no plan at {plan}")
        else:
            errs += check_plan(work, t, plan.read_text(), repo)
    for e in errs:
        print(f"FAIL {e}")
    if errs:
        sys.exit(1)
    print("OK trace" + (f" {ticket}" if ticket else ""))


def load_categories(work):
    f = Path(work).resolve().parent / "context" / "testing.md"
    m = re.search(r"^categories:\s*(.+)$", f.read_text(), re.M) if f.exists() else None
    return [c.strip() for c in m.group(1).split(",")] if m else None


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def check_plan(work, t, text, repo):
    errs, tid, num = [], t["id"], t["id"].split("-")[1]
    # functional tests: | FT-<ticket>.<k> | covers | …
    fts = {}
    for line in text.splitlines():
        if re.match(r"^\|\s*FT-", line):
            c = cells(line)
            if c[0] in fts:
                errs.append(f"{tid}: duplicate {c[0]}")
            if not re.fullmatch(rf"FT-{num}\.\d+", c[0]):
                errs.append(f"{tid}: bad test id {c[0]} (want FT-{num}.<k>)")
            fts[c[0]] = set(re.findall(r"SC-\d+|OP-\d+:[a-z-]+", c[1] if len(c) > 1 else ""))
    covered = set().union(*fts.values()) if fts else set()
    for sc in t["scenarios"]:
        if sc not in covered:
            errs.append(f"{tid}: {sc} has no functional test")
    for f, cov in fts.items():
        for sc in (x for x in cov if x.startswith("SC-")):
            if sc not in t["scenarios"]:
                errs.append(f"{f}: covers {sc}, not in {tid}")
    # operation matrix: header `| Op | <categories> |`, rows `| OP-n … |`
    lines = text.splitlines()
    head = next((cells(l) for l in lines if re.match(r"^\|\s*Op\s*\|", l)), None)
    ops = [cells(l) for l in lines if re.match(r"^\|\s*OP-\d+", l)]
    if not head or not ops:
        errs.append(f"{tid}: operation matrix missing or empty")
    else:
        cats = load_categories(work)
        if cats and head[1:] != cats:
            errs.append(f"{tid}: matrix columns {head[1:]} != testing.md categories {cats}")
        op_ids = set()
        for row in ops:
            op = re.match(r"OP-\d+", row[0]).group(0)
            op_ids.add(op)
            if len(row) != len(head):
                errs.append(f"{op}: {len(row) - 1} cells, want {len(head) - 1}")
                continue
            for cat, cell in zip(head[1:], row[1:]):
                where = f"{op}:{cat}"
                if not cell:
                    errs.append(f"{where}: empty cell")
                elif cell.lower().startswith("n/a"):
                    if not re.match(r"n/a:\s*\S", cell, re.I):
                        errs.append(f"{where}: n/a needs ': <reason>'")
                else:
                    ids = [x.strip() for x in cell.split(",")]
                    for i in ids:
                        if i not in fts:
                            errs.append(f"{where}: {i} not in functional tests table")
                        elif where not in fts[i]:
                            errs.append(f"{where}: {i} does not list {where} in Covers")
        for f, cov in fts.items():
            for x in (x for x in cov if x.startswith("OP-")):
                if x.split(":")[0] not in op_ids:
                    errs.append(f"{f}: covers unknown {x}")
    # FT ids present in code
    if repo:
        root = Path(repo).resolve()
        skip = {"work", "context", ".git", "node_modules"}
        code = "\n".join(p.read_text(errors="ignore") for p in root.rglob("*")
                         if p.is_file() and not skip & set(p.relative_to(root).parts))
        for f in fts:
            if not re.search(rf"{re.escape(f)}(?![\d.])", code):
                errs.append(f"{f}: not found in code under {repo}")
    return errs


def cmd_status(work, ticket=None):
    _, tickets = load_tickets(work)
    rows = [t for t in tickets if ticket in (None, t["id"])]
    if not rows:
        die(f"unknown ticket {ticket}")
    for t in rows:
        links = (f" part_of={t['part_of']}" if t["part_of"] else "") + (
            f" depends_on={','.join(t['depends_on'])}" if t["depends_on"] else "")
        print(f"{t['id']}: " + " ".join(f"{k}={t[k]}" for k in STATE_KEYS) + links)


def cmd_set(work, ticket, pairs):
    scope, tickets = load_tickets(work)
    t = next((t for t in tickets if t["id"] == ticket), None)
    if not t:
        die(f"unknown ticket {ticket}")
    before = t["status"]
    for p in pairs:
        k, _, v = p.partition("=")
        if k == "status":
            if v not in STATUSES:
                die(f"bad status {v}")
            t[k] = v
        elif k in INT_KEYS:
            t[k] = t[k] + int(v[1:]) if v.startswith("+") else int(v)
        else:
            die(f"cannot set {k}")
    with db(work) as con:
        con.execute("UPDATE tickets SET status=?, build_tries=?, plan_tries=? WHERE scope=? AND id=?",
                    (t["status"], t["build_tries"], t["plan_tries"], scope, ticket))
        if t["status"] != before:  # who moved it and why: FX_MOVE_* from the engine or the agent's run
            con.execute("INSERT INTO ticket_moves VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                scope, ticket, datetime.now(timezone.utc).isoformat(), before, t["status"],
                os.environ.get("FX_MOVE_BY") or "fx", os.environ.get("FX_MOVE_RUN") or None,
                os.environ.get("FX_MOVE_REASON", "")))
    print(f"{ticket}: " + " ".join(f"{k}={t[k]}" for k in STATE_KEYS))


def cmd_next_ids(work):
    """Next free number per ID kind, scanning every requirement document (IDs are never reused)."""
    text = "\n".join(
        f.read_text(errors="ignore") for d in rq_dirs(work) for f in d.rglob("*") if f.is_file()
    )
    out = [f"RQ-{max([int(d.name[3:]) for d in rq_dirs(work)], default=0) + 1}"]
    for kind in ("REQ", "SC", "TKT", "Q", "NFR"):
        nums = [int(n) for n in re.findall(rf"\b{kind}-(\d+)\b", text)]
        out.append(f"{kind}-{max(nums, default=0) + 1}")
    print(" ".join(out))


def _adr_numbers(folder):
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [int(m.group(1)) for f in folder.glob("ADR-*.md") if (m := re.fullmatch(r"ADR-(\d+)\.md", f.name))]


def cmd_next_adr(work, adr_dir, ticket, repo):
    """Reserve the next ADR number of `repo` for `ticket`. Tickets planned before one another merges used to
    read the same highest number on main and both write ADR-n: the reservation makes numbers unique."""
    if not re.fullmatch(r"TKT-\d+", ticket):
        die(f"bad ticket {ticket}")
    scope = os.environ.get("FX_SCOPE", "")
    pending = Path(work) / "adr" / repo if repo else Path(work) / "adr"
    seen = _adr_numbers(adr_dir) + _adr_numbers(pending)
    con = db(work)
    try:
        con.execute("BEGIN IMMEDIATE")  # two plans reserving at once never get the same number
        row = con.execute("SELECT MAX(n) FROM adr_ids WHERE scope=? AND repo=?", (scope, repo)).fetchone()
        n = max([*seen, row[0] or 0]) + 1
        con.execute("INSERT INTO adr_ids VALUES (?, ?, ?, ?, ?)",
                    (scope, repo, n, ticket, datetime.now(timezone.utc).isoformat()))
        con.commit()
    finally:
        con.close()
    print(f"ADR-{n}")


def cmd_adr(ctx, adr, status):
    if status not in ADR_STATUSES and not re.fullmatch(r"superseded by ADR-\d+", status):
        die(f"bad ADR status {status}")
    f = Path(ctx) / "adr" / f"{adr}.md"
    idx = Path(ctx) / "adr" / "INDEX.md"
    if not f.exists():
        die(f"missing {f}")
    f.write_text(re.sub(r"^status: .*$", f"status: {status}", f.read_text(), count=1, flags=re.M))
    if idx.exists():  # legacy human index; ADR files are the record
        short = status.split()[0]
        idx.write_text(re.sub(rf"^(- {adr}) \[[^\]]+\]", rf"\1 [{short}]", idx.read_text(), flags=re.M))
    print(f"{adr}: {status}")


def main(a):
    if len(a) < 2 or a[0] in ("-h", "--help"):
        die(__doc__)
    c, rest = a[0], a[1:]
    if c == "map-check":
        cmd_map_check(rest[0])
    elif c == "status":
        cmd_status(rest[0], rest[1] if len(rest) > 1 else None)
    elif c == "ready":
        cmd_ready(rest[0])
    elif c == "tickets":
        cmd_tickets(rest[0])
    elif c == "board":
        cmd_board(rest[0])
    elif c == "next-ids":
        cmd_next_ids(rest[0])
    elif c == "trace-check":
        repo = rest[rest.index("--repo") + 1] if "--repo" in rest else None
        pos = [x for i, x in enumerate(rest) if x != "--repo" and (i == 0 or rest[i - 1] != "--repo")]
        cmd_trace_check(pos[0], pos[1] if len(pos) > 1 else None, repo)
    elif c == "retitle" and len(rest) >= 3:
        cmd_retitle(rest[0], rest[1], " ".join(rest[2:]))
    elif c == "set" and len(rest) >= 3:
        cmd_set(rest[0], rest[1], rest[2:])
    elif c == "next-adr" and len(rest) >= 3:
        repo = rest[rest.index("--repo") + 1] if "--repo" in rest else ""
        cmd_next_adr(rest[0], rest[1], rest[2], repo)
    elif c == "adr" and len(rest) >= 3:
        cmd_adr(rest[0], rest[1], " ".join(rest[2:]))
    else:
        die(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
