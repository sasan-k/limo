#!/usr/bin/env python3
"""QA helper: starts the app under test and records proof of what it does. Stdlib only.

  qa serve <name> --url URL [--timeout S] -- <command…>   start the app in the background, wait until URL answers
  qa stop [name]                                          stop what serve started (all without a name)
  qa http <name> <curl arguments…>                        run curl; keep the request and the response
  qa run <name> -- <command…>                             run a command; keep its output and exit code
  qa browser <name> <script.mjs> [--base URL]             run a browser script; keep the video and screenshots
  qa check                                                is result.json complete and backed by evidence?

Everything goes to $QA_DIR (Limo sets it: work/qa/TKT-n/<round>/). The evidence files are written here, by the
tool, from what really happened; the agent only points to them in result.json.
"""

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

FACTORY = Path(__file__).resolve().parent.parent
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
EVIDENCE = (".json", ".png", ".webm")
RESULTS = ("passed", "failed", "blocked")
CHECK_RESULTS = ("passed", "failed", "skipped")
BODY_MAX = 64_000
SECRET_HEADER = re.compile(r"^(\s*(?:proxy-)?authorization|\s*(?:set-)?cookie|\s*[\w-]*(?:token|api-?key|secret)[\w-]*)\s*:.*$", re.I)
USER_FLAGS = ("-u", "--user", "-b", "--cookie", "--oauth2-bearer")


def die(message):
    print(f"qa: {message}", file=sys.stderr)
    sys.exit(1)


def qa_dir():
    folder = os.environ.get("QA_DIR")
    if not folder:
        die("QA_DIR is not set: qa works only inside a QA run")
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def named(name):
    if not NAME.match(name) or name == "result":
        die(f"bad name {name!r}: lower-case letters, digits and dashes")
    return name


def split_command(args, what):
    if "--" not in args or not args[args.index("--") + 1 :]:
        die(f"{what}: put the command after --")
    at = args.index("--")
    return args[:at], args[at + 1 :]


def option(args, flag, default=None):
    if flag not in args:
        return default
    at = args.index(flag)
    if at + 1 >= len(args):
        die(f"{flag} needs a value")
    value = args[at + 1]
    del args[at : at + 2]
    return value


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- the app under test ----------
def answers(url):
    """Something answers at the URL (any HTTP status counts)."""
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=3).close()
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False
    return True


def started_at(pid):
    """When the process started, to tell it from a later one that got the same pid; '' when it is gone."""
    out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return out.stdout.strip()


def servers(folder):
    file = folder / ".servers.json"
    return json.loads(file.read_text()) if file.is_file() else []


def save_servers(folder, rows):
    (folder / ".servers.json").write_text(json.dumps(rows))


def group_alive(pid):
    try:
        os.killpg(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def stop_servers(folder, name=None):
    """Stop the process groups serve started (never a process it did not start); returns their names."""
    rows, stopped = servers(folder), []
    for row in [r for r in rows if name in (None, r["name"])]:
        leader = started_at(row["pid"])
        # the leader may have ended and left children: its pid stays reserved while its group lives
        if group_alive(row["pid"]) and leader in ("", row["started"]):
            for sig, wait in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 1.0)):
                try:
                    os.killpg(row["pid"], sig)
                except ProcessLookupError:
                    break
                until = time.monotonic() + wait
                while group_alive(row["pid"]) and time.monotonic() < until:
                    time.sleep(0.05)
        stopped.append(row["name"])
    save_servers(folder, [r for r in rows if r["name"] not in stopped])
    return stopped


def cmd_serve(args):
    options, command = split_command(args, "serve")
    url = option(options, "--url") or die("serve needs --url")
    limit = float(option(options, "--timeout", "120"))
    if len(options) != 1:
        die("serve <name> --url URL -- <command…>")
    name, folder = named(options[0]), qa_dir()
    if any(r["name"] == name for r in servers(folder)):
        die(f"{name} is already started: qa stop {name}")
    if answers(url):  # it would be tested instead of this ticket's code
        die(f"something already answers at {url}, and it is not this ticket's app: use another port")
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    log = logs / f"{name}.log"
    with log.open("wb") as out:
        proc = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True
        )
    row = {"name": name, "pid": proc.pid, "started": started_at(proc.pid), "url": url}
    save_servers(folder, [*servers(folder), row])
    until = time.monotonic() + limit
    while time.monotonic() < until:
        code = proc.poll()
        if code:
            stop_servers(folder, name)
            die(f"{name} ended with exit {code}. Its log ends:\n{tail(log)}")
        if answers(url):
            print(f"{name} answers at {url} (log: {log})")
            return
        time.sleep(0.3)
    stop_servers(folder, name)
    die(f"{name} did not answer at {url} within {limit:.0f} s. Its log ends:\n{tail(log)}")


def tail(path, size=3000):
    return path.read_text(errors="replace")[-size:]


# ---------- evidence ----------
def mask_header(line):
    return SECRET_HEADER.sub(lambda m: f"{m.group(1)}: ***", line)


SECRET_PARAM = re.compile(r"([?&][^=&\s]*(?:token|key|secret|password|signature)[^=&\s]*=)[^&\s]+", re.I)


def shown_command(argv):
    """The command as a person reads it, credentials masked."""
    out, hide = [], False
    for arg in argv:
        out.append("***" if hide else SECRET_PARAM.sub(r"\1***", mask_header(arg)))
        hide = arg in USER_FLAGS
    return shlex.join(out)


def text_of(data):
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return f"[{len(data)} bytes, not text]"
    return text if len(text) <= BODY_MAX else text[:BODY_MAX] + f"\n… [{len(text) - BODY_MAX} characters cut]"


def keep(folder, name, record):
    file = folder / f"{name}.json"
    if file.exists():
        die(f"{file.name} exists: use another name, one per call")
    file.write_text(json.dumps(record, indent=2))
    print(f"evidence: {file.name}")


def cmd_http(args):
    if len(args) < 2:
        die("http <name> <curl arguments…>")
    name, rest, folder = named(args[0]), args[1:], qa_dir()
    if rest[0] == "curl":
        rest = rest[1:]
    with tempfile.TemporaryDirectory() as tmp:
        head, body = Path(tmp) / "head", Path(tmp) / "body"
        command = ["curl", "-sS", "--max-time", "60", "-D", str(head), "-o", str(body)]
        done = subprocess.run(
            [*command, "-w", "%{http_code} %{time_total}", *rest], capture_output=True, text=True, check=False
        )
        code, _, seconds = done.stdout.strip().partition(" ")
        headers = head.read_text(errors="replace") if head.is_file() else ""
        response = text_of(body.read_bytes()) if body.is_file() else ""
    blocks = [b for b in re.split(r"\r?\n\r?\n", headers) if b.strip()]
    lines = [mask_header(line.rstrip()) for line in (blocks[-1].splitlines() if blocks else [])]
    record = {
        "kind": "http",
        "command": shown_command(["curl", *rest]),
        "at": now(),
        "status": int(code) if code.isdigit() else 0,
        "seconds": float(seconds or 0),
        "headers": lines,
        "body": response,
        "error": done.stderr.strip() if done.returncode else "",
    }
    keep(folder, name, record)
    print("\n".join([*lines, "", response[:4000]]))
    if done.returncode:
        die(f"curl failed (exit {done.returncode}): {done.stderr.strip()}")


def cmd_run(args):
    options, command = split_command(args, "run")
    if len(options) != 1:
        die("run <name> -- <command…>")
    name, folder = named(options[0]), qa_dir()
    began = time.monotonic()
    done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    output = text_of(done.stdout + done.stderr)
    record = {
        "kind": "command",
        "command": shown_command(command),
        "at": now(),
        "exit": done.returncode,
        "seconds": round(time.monotonic() - began, 3),
        "output": output,
    }
    keep(folder, name, record)
    print(f"exit {done.returncode}\n{output[-4000:]}")


def cmd_browser(args):
    base = option(args, "--base", "")
    if len(args) != 2:
        die("browser <name> <script.mjs> [--base URL]")
    name, script, folder = named(args[0]), Path(args[1]).resolve(), qa_dir()
    if not script.is_file():
        die(f"no script at {script}")
    if not (FACTORY / "ui" / "node_modules" / "playwright").is_dir():
        die("Limo's browser is not installed: run `mise run setup` in Limo's folder")
    node = ["node", str(FACTORY / "scripts" / "qa-browser.mjs"), str(folder), name, str(script), base]
    # Limo's own node, whatever version the project under test pins
    done = subprocess.run(["mise", "-C", str(FACTORY), "exec", "--", *node], check=False)
    sys.exit(done.returncode)


# ---------- the verdict ----------
def problems(folder):
    """What is wrong with result.json (empty: it is complete, and each check has evidence that exists)."""
    file = Path(folder) / "result.json"
    if not file.is_file():
        return ["result.json is missing"]
    try:
        data = json.loads(file.read_text())
    except ValueError as e:
        return [f"result.json is not valid JSON: {e}"]
    if not isinstance(data, dict):
        return ["result.json must be an object"]
    out = []
    result, checks = data.get("result"), data.get("checks")
    if result not in RESULTS:
        out.append(f"result must be one of {', '.join(RESULTS)}")
    if not isinstance(data.get("summary"), str) or not data["summary"].strip():
        out.append("summary is missing")
    if not isinstance(checks, list):
        return [*out, "checks must be a list"]
    for i, check in enumerate(checks, 1):
        out += [f"check {i}: {p}" for p in check_problems(Path(folder), check)]
    if out:
        return out
    states = [c["result"] for c in checks]
    if result == "passed" and ("failed" in states or "passed" not in states):
        out.append("result passed needs at least one passed check and no failed one")
    if result == "failed" and "failed" not in states:
        out.append("result failed needs a failed check")
    return out


def check_problems(folder, check):
    if not isinstance(check, dict):
        return ["must be an object"]
    out = [f"{key} is missing" for key in ("title", "note") if not str(check.get(key) or "").strip()]
    if check.get("result") not in CHECK_RESULTS:
        return [*out, f"result must be one of {', '.join(CHECK_RESULTS)}"]
    evidence = check.get("evidence", [])
    if not isinstance(evidence, list) or not all(isinstance(e, str) for e in evidence):
        return [*out, "evidence must be a list of file names"]
    if check["result"] != "skipped" and not evidence:
        out.append("no evidence: a check that ran names the files that show it")
    for name in evidence:
        bad = "/" in name or name == "result.json" or not name.endswith(EVIDENCE)
        if bad or not (folder / name).is_file():
            out.append(f"no evidence file {name}")
    return out


def cmd_check(_args):
    found = problems(qa_dir())
    if found:
        die("result.json is not ready:\n- " + "\n- ".join(found))
    print("result.json is complete")


def cmd_stop(args):
    print("stopped: " + (", ".join(stop_servers(qa_dir(), args[0] if args else None)) or "nothing"))


COMMANDS = {
    "serve": cmd_serve, "stop": cmd_stop, "http": cmd_http, "run": cmd_run, "browser": cmd_browser, "check": cmd_check,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (["--help"], ["-h"]) else 2)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
