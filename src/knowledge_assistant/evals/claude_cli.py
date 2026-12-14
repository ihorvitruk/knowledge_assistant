"""The judge through the Claude Code command line (`claude -p`), which runs on the user's Claude subscription.

Story 6.3 allows a cloud judge during development. There is no API key here, but the `claude` command is
logged in, and `claude -p` answers one prompt and exits. It is started with no tools, no MCP servers and no
settings files, so it only reads the prompt and writes the grade; the session is not saved. Each call takes
several seconds (the command starts each time) and counts against the subscription's usage limits.
The text sent (the question, the answer, the cited passages) leaves the machine: the eval set only, never
real questions.
"""

import json
import subprocess

from knowledge_assistant.llm import LLMError, parse_json_object

TIMEOUT_SECONDS = 300


def claude_command(model: str, system: str) -> list[str]:
    return [
        "claude", "-p", "--model", model, "--system-prompt", system, "--tools", "", "--strict-mcp-config",
        "--setting-sources", "", "--no-session-persistence", "--output-format", "json",
    ]  # fmt: skip


def claude_json(system: str, user: str, *, model: str, attempts: int = 2, run=subprocess.run) -> dict:
    """One JSON object from `claude -p`; the user text goes in on stdin. `run` is replaceable for tests."""
    problem = ""
    for _ in range(attempts):
        try:
            done = run(claude_command(model, system), input=user, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        except FileNotFoundError as error:
            raise LLMError("the `claude` command is not installed or not on the PATH") from error
        except subprocess.TimeoutExpired:
            problem = f"`claude -p` gave no answer in {TIMEOUT_SECONDS} s"
            continue
        if done.returncode != 0:
            problem = f"`claude -p` failed: {(done.stderr or done.stdout).strip()[:300]}"
            continue
        try:
            envelope = json.loads(done.stdout)
        except ValueError:
            problem = "`claude -p` did not answer with JSON"
            continue
        if envelope.get("is_error"):
            problem = f"`claude -p` reported an error: {str(envelope.get('result'))[:300]}"
            continue
        data = parse_json_object(str(envelope.get("result", "")))
        if data is not None:
            return data
        problem = "the judge did not answer with a JSON object"
    raise LLMError(problem)
