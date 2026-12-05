import json
import subprocess

import pytest

from homeostat.comfort import parser
from homeostat.llm import claude_cli, remote_order
from homeostat.llm.claude_cli import ClaudeCli, ClaudeError, NotJson

PEOPLE = ["ava", "ben", "cleo"]
INIT = {
    "type": "system",
    "subtype": "init",
    "tools": ["StructuredOutput"],
    "mcp_servers": [],
    "plugins": [{"name": "cc-plugin-privacy", "path": "builtin", "source": "cc-plugin-privacy@builtin"}],
    "model": "claude-haiku-5-5",
}
INTENT = {
    "complaint": True,
    "person": "cleo",
    "dimension": "temperature",
    "direction": "more",
    "magnitude": 2,
    "confidence": 0.9,
}


def stream(*events) -> bytes:
    return "\n".join(json.dumps(e) for e in events).encode() + b"\n"


def result(answer=None, text=None) -> dict:
    out = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2}
    if answer is not None:
        out["structured_output"] = answer
        out["result"] = json.dumps(answer)
    else:
        out["result"] = text
    return out


class FakeRunner:
    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls: list[tuple[list[str], bytes, float, str]] = []

    def __call__(self, cmd, stdin, timeout, cwd):
        self.calls.append((cmd, stdin, timeout, cwd))
        out = self.outputs.pop(0)
        if isinstance(out, BaseException):
            raise out
        return 0, out, b""


@pytest.fixture()
def cli(monkeypatch, tmp_path):
    exe = tmp_path / "claude.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("HOMEOSTAT_CLAUDE_BIN", str(exe))
    monkeypatch.setenv("HOMEOSTAT_LLM", "claude")

    def make(*outputs):
        c = ClaudeCli(FakeRunner(*outputs))
        monkeypatch.setattr(claude_cli, "CLAUDE", c)
        monkeypatch.setattr(parser, "CLAUDE", c)
        return c

    return make


def test_provider_order_from_env(monkeypatch):
    monkeypatch.setenv("HOMEOSTAT_LLM", "auto")
    assert remote_order() == ["claude", "gemini"]
    monkeypatch.setenv("HOMEOSTAT_LLM", "nonsense")
    assert remote_order() == ["claude", "gemini"]
    assert remote_order("local") == [] and remote_order("gemini") == ["gemini"]


def test_happy_path_is_isolated_and_labelled(cli):
    c = cli(stream(INIT, result(INTENT)))
    intent, note = parser.parse("cleo is turning into an icicle", "ava", PEOPLE)
    assert note is None
    assert (intent.parser, intent.model, intent.person, intent.dimension, intent.direction, intent.magnitude) == (
        "claude-cli",
        "claude-haiku-5-5",
        "cleo",
        "temperature",
        1,
        2.0,
    )
    cmd, stdin, timeout, cwd = c.runner.calls[0]
    for flag in ("-p", "--safe-mode", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in cmd
    assert cmd[cmd.index("--tools") + 1] == "" and cmd[cmd.index("--setting-sources") + 1] == ""
    assert cmd[cmd.index("--model") + 1] == "haiku" and "--json-schema" in cmd
    assert not any("bypass" in a or "dangerously" in a for a in cmd)
    assert timeout == 30 and "homeostat-claude-" in cwd
    msg = json.loads(stdin)
    assert msg["type"] == "user" and "icicle" in msg["message"]["content"][-1]["text"]


def test_non_json_answer_is_retried_once(cli):
    c = cli(stream(INIT, result(text="Sure! The person is cold.")), stream(INIT, result(INTENT)))
    intent, _ = parser.parse("brr", "ava", PEOPLE)
    assert intent.parser == "claude-cli" and len(c.runner.calls) == 2


def test_two_non_json_answers_fall_back_with_note(cli):
    c = cli(stream(INIT, result(text="no")), stream(INIT, result(text="still no")))
    intent, note = parser.parse("too bright", "ava", PEOPLE)
    assert intent.parser == "deterministic" and "NotJson" in note and "deterministic" in note
    ok, why = c.available()
    assert not ok and "retry in" in why


def test_timeout_falls_back(cli):
    cli(subprocess.TimeoutExpired(["claude"], 30))
    intent, note = parser.parse("too loud", "ava", PEOPLE)
    assert intent.parser == "deterministic" and "TimeoutExpired" in note


def test_missing_binary_falls_through_without_running(cli, monkeypatch, tmp_path):
    c = cli()
    monkeypatch.setenv("HOMEOSTAT_CLAUDE_BIN", str(tmp_path / "nope.exe"))
    intent, note = parser.parse("too cold", "ava", PEOPLE)
    assert intent.parser == "deterministic" and "claude CLI not found" in note and c.runner.calls == []


@pytest.mark.parametrize(
    "out",
    [
        b"caveman mode on. me answer.\n" + stream(INIT, result(INTENT)),
        stream(
            INIT, {"type": "system", "subtype": "hook_started", "hook_name": "SessionStart:startup"}, result(INTENT)
        ),
        stream({**INIT, "tools": ["StructuredOutput", "Bash"]}, result(INTENT)),
        stream({**INIT, "mcp_servers": [{"name": "context-mode"}]}, result(INTENT)),
        stream({**INIT, "plugins": [{"name": "caveman", "source": "caveman@user"}]}, result(INTENT)),
    ],
)
def test_polluted_output_is_rejected(cli, out):
    c = cli(out)
    with pytest.raises(ClaudeError) as e:
        c.ask(system="s", text="t", schema={}, model="haiku", timeout=30)
    assert not isinstance(e.value, NotJson)


def test_vision_sends_base64_image_block(cli):
    c = cli(stream(INIT, result({"items": [], "dishes": []})))
    c.ask(system="s", text="t", schema={}, model="sonnet", timeout=90, image=b"\xff\xd8jpeg", media_type="image/jpeg")
    block = json.loads(c.runner.calls[0][1])["message"]["content"][0]
    assert block["type"] == "image" and block["source"]["type"] == "base64" and block["source"]["data"] == "/9hqcGVn"
