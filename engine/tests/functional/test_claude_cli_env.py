import json
from pathlib import Path

from limo.llm.claude_cli import ClaudeCli
from limo.llm.ports import CliRequest


def test_cli_gets_the_mcp_tool_timeout(tmp_path: Path) -> None:
    """The claude CLI is started with MCP_TOOL_TIMEOUT, so a long run_command is not cut off by the CLI."""
    binary = tmp_path / "claude"
    event = {"type": "result", "subtype": "success", "result": "$MCP_TOOL_TIMEOUT"}
    binary.write_text(
        f"#!/bin/sh\necho '{json.dumps(event)}' | sed \"s/\\$MCP_TOOL_TIMEOUT/$MCP_TOOL_TIMEOUT/\"\n"
    )
    binary.chmod(0o755)
    request = CliRequest(
        model="m",
        task="t",
        system_prompt_file=tmp_path / "SKILL.md",
        mcp_config_file=tmp_path / "mcp.json",
        cwd=tmp_path / "cwd",
        timeout_s=10,
        tool_timeout_s=630,
    )
    result = ClaudeCli(str(binary)).run(request, lambda _: None)
    assert result.text == "630000"
