WRITE_AGENT = ("read_file", "list_files", "grep", "read_ref", "write_file", "edit_file", "run_command")

ALLOWLISTS: dict[str, tuple[str, ...]] = {
    "architecture": WRITE_AGENT,
    "spec": WRITE_AGENT,
    "plan": WRITE_AGENT,
    "close": WRITE_AGENT,
    "build": WRITE_AGENT,  # the plan leads; reads and searches outside it when Build must (own judgment)
    "verify": ("read_file", "list_files", "grep", "read_ref", "run_command"),
    # finds the root cause itself: reads anything, git and fx only to look, Limo's database, the MR
    "resolver": ("read_file", "list_files", "grep", "run_command", "db_query", "host_query"),
    "guide": ("read_file", "list_files", "grep", "write_file", "edit_file"),
    "auditor": ("read_file", "list_files", "grep", "write_file", "edit_file"),
    "triage": (),  # one-shot judge of new MR feedback: everything it needs is in its task, no tools
    # why a ticket keeps looping: reads everything, git and the database read-only, writes only its diagnosis
    "troubleshooter": (
        "read_file",
        "list_files",
        "grep",
        "write_file",
        "edit_file",
        "run_command",
        "db_query",
    ),
}
