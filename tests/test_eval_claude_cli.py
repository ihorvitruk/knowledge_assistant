import json
import subprocess

import pytest

from knowledge_assistant.evals.claude_cli import claude_command, claude_json
from knowledge_assistant.llm import LLMError


def runner(*outputs, calls=None):
    remaining = list(outputs)

    def run(command, *, input, capture_output, text, timeout):
        if calls is not None:
            calls.append((command, input))
        code, out = remaining.pop(0)
        return subprocess.CompletedProcess(command, code, stdout=out, stderr="bad" if code else "")

    return run


def envelope(result: str, error: bool = False) -> str:
    return json.dumps({"type": "result", "is_error": error, "result": result})


def test_the_grade_is_read_from_the_result_and_the_prompt_goes_in_on_stdin():
    calls = []

    data = claude_json("rules", "the answer", model="sonnet", run=runner((0, envelope('Sure: {"relevant": true}')), calls=calls))

    assert data == {"relevant": True}
    command, given = calls[0]
    assert command[:4] == ["claude", "-p", "--model", "sonnet"] and "rules" in command and given == "the answer"


def test_the_command_has_no_tools_no_mcp_and_no_settings():
    command = claude_command("sonnet", "s")

    assert command[command.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in command and command[command.index("--setting-sources") + 1] == ""


def test_a_failed_or_unparsable_answer_is_asked_again_then_an_error():
    assert claude_json("s", "u", model="m", run=runner((1, ""), (0, envelope('{"a": 1}')))) == {"a": 1}
    with pytest.raises(LLMError, match="JSON object"):
        claude_json("s", "u", model="m", run=runner((0, envelope("no json")), (0, envelope("still none"))))
    with pytest.raises(LLMError, match="reported an error"):
        claude_json("s", "u", model="m", run=runner((0, envelope("limit", True)), (0, envelope("limit", True))))
