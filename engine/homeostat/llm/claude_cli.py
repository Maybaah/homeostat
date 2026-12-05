from __future__ import annotations

import base64
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger("homeostat.llm")

PARSE_MODEL = "haiku"
VISION_MODEL = "sonnet"
PARSE_TIMEOUT = 30.0
VISION_TIMEOUT = 90.0
PROBE_TIMEOUT = 30.0
FAIL_BACKOFF_S = 600.0
MAX_TURNS = "2"
ISOLATION = [
    "--safe-mode",
    "--setting-sources",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--tools",
    "",
]
PROBE_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}

Runner = Callable[[list[str], bytes, float, str], tuple[int, bytes, bytes]]


class ClaudeError(RuntimeError):
    pass


class NotJson(ClaudeError):
    pass


def run_subprocess(cmd: list[str], stdin: bytes, timeout: float, cwd: str) -> tuple[int, bytes, bytes]:
    p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout, cwd=cwd, check=False)
    return p.returncode, p.stdout, p.stderr


def binary() -> str | None:
    override = os.environ.get("HOMEOSTAT_CLAUDE_BIN")
    if override:
        return override if os.path.isfile(override) else None
    return shutil.which("claude")


def command(exe: str, model: str, schema: dict[str, Any], system: str) -> list[str]:
    return [
        exe,
        "-p",
        *ISOLATION,
        "--model",
        model,
        "--max-turns",
        MAX_TURNS,
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-hook-events",
        "--json-schema",
        json.dumps(schema),
        "--system-prompt",
        system,
    ]


def read_stream(out: bytes) -> tuple[dict[str, Any], str | None]:
    """Parse the CLI's stream-json output. Raises ClaudeError when anything but the CLI's own events shows up
    (hook output, plugin tools, MCP servers), NotJson when the answer is not a JSON object."""
    events = []
    for line in out.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except ValueError:
            raise ClaudeError(f"polluted output, non-JSON line {line[:200]!r}") from None
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init is None:
        raise ClaudeError(f"no init event in output {out[:200]!r}")
    hooks = [e for e in events if e.get("type") == "system" and str(e.get("subtype", "")).startswith("hook")]
    if hooks:
        raise ClaudeError(f"a hook fired ({hooks[0].get('hook_name') or hooks[0].get('subtype')}); refusing the answer")
    extra_tools = set(init.get("tools") or []) - {"StructuredOutput"}
    if extra_tools or init.get("mcp_servers"):
        raise ClaudeError(f"isolation failed: tools {sorted(extra_tools)}, MCP {init.get('mcp_servers')}")
    foreign = [p.get("name") for p in init.get("plugins") or [] if not str(p.get("source", "")).endswith("@builtin")]
    if foreign:
        raise ClaudeError(f"isolation failed: user plugins loaded {foreign}")
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    if result is None:
        raise NotJson("no result event")
    if result.get("is_error"):
        raise ClaudeError(f"CLI error {result.get('subtype')}: {str(result.get('result'))[:200]}")
    answer = result.get("structured_output")
    if not isinstance(answer, dict):
        try:
            answer = json.loads(str(result.get("result") or "").strip())
        except ValueError:
            answer = None
    if not isinstance(answer, dict):
        raise NotJson(f"answer is not a JSON object: {str(result.get('result'))[:200]!r}")
    return answer, init.get("model")


class ClaudeCli:
    """Headless Claude Code CLI (`claude -p`) as an LLM provider: isolated from user settings, hooks, plugins and
    MCP servers, no tools except the structured-output one, run in an empty temp directory."""

    def __init__(self, runner: Runner | None = None) -> None:
        self.runner = runner or run_subprocess
        self.calls = 0
        self.model: str | None = None
        self._lock = threading.Lock()
        self._failed: tuple[float, str] | None = None

    def available(self) -> tuple[bool, str]:
        if binary() is None:
            return False, f"claude CLI not found ({os.environ.get('HOMEOSTAT_CLAUDE_BIN') or 'not on PATH'})"
        with self._lock:
            if self._failed and time.monotonic() - self._failed[0] < FAIL_BACKOFF_S:
                left = FAIL_BACKOFF_S - (time.monotonic() - self._failed[0])
                return False, f"{self._failed[1]} (retry in {left:.0f}s)"
        return True, "ok"

    def failed(self, reason: str) -> None:
        with self._lock:
            self._failed = (time.monotonic(), reason)

    def probe(self) -> tuple[bool, str]:
        ok, why = self.available()
        if not ok:
            return ok, why
        try:
            self.ask(
                system="Reply with JSON only.",
                text="Is this working?",
                schema=PROBE_SCHEMA,
                model=PARSE_MODEL,
                timeout=PROBE_TIMEOUT,
            )
        except ClaudeError as e:
            self.failed(str(e))
            return False, str(e)
        return True, "ok"

    def ask(
        self,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        model: str,
        timeout: float,
        image: bytes | None = None,
        media_type: str = "image/jpeg",
    ) -> tuple[dict[str, Any], str | None]:
        exe = binary()
        if exe is None:
            raise ClaudeError("claude CLI not found")
        content: list[dict[str, Any]] = []
        if image is not None:
            data = base64.b64encode(image).decode()
            content.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
        content.append({"type": "text", "text": text})
        stdin = (json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n").encode()
        cmd = command(exe, model, schema, system)
        last: NotJson | None = None
        for _ in range(2):
            with tempfile.TemporaryDirectory(prefix="homeostat-claude-") as cwd:
                self.calls += 1
                try:
                    rc, out, err = self.runner(cmd, stdin, timeout, cwd)
                except subprocess.TimeoutExpired:
                    raise ClaudeError(f"TimeoutExpired: no answer within {timeout:.0f} s") from None
                except OSError as e:
                    raise ClaudeError(f"could not start {exe}: {type(e).__name__}: {e}") from None
            if rc != 0 and not out.strip():
                raise ClaudeError(f"exit {rc}: {err.decode('utf-8', 'replace').strip()[:200]!r}")
            try:
                answer, used = read_stream(out)
            except NotJson as e:
                last = e
                log.warning("claude-cli gave no JSON, retrying once: %s", e)
                continue
            self.model = used or self.model
            return answer, used
        raise NotJson(f"no JSON object after a retry ({last})")


CLAUDE = ClaudeCli()

MODULE = "llm.claude"


def register(engine: Any, area: str) -> None:
    """Register the shared Claude CLI module once and probe the CLI once at startup, in a background thread."""
    from ..llm import remote_order
    from ..models.core import DataSource, ModuleInfo

    if engine.modules.get(MODULE) is not None:
        return
    wanted = "claude" in remote_order()

    def info(status: str, why: str) -> ModuleInfo:
        return ModuleInfo(
            id=MODULE,
            area=area,
            label="Claude via headless Claude Code CLI",
            kind="model",
            status=status,  # type: ignore[arg-type]
            source=DataSource(
                kind="api",
                name="Claude Code CLI (claude -p)",
                note=f"{PARSE_MODEL} for chat, {VISION_MODEL} for photos",
            ),
            description="First LLM provider for chat feedback parsing and fridge photos: `claude -p` in safe mode with "
            "no tools, settings, hooks, plugins or MCP servers, JSON-schema output; Gemini through the Worker and the "
            f"local models follow. {why}",
        )

    ok, why = CLAUDE.available()
    if not wanted:
        why = f"Not used: HOMEOSTAT_LLM={os.environ.get('HOMEOSTAT_LLM')}."
        ok = False
    engine.register(info("degraded", why if not ok else "Checking the CLI login."))
    if not ok:
        return

    def probe() -> None:
        good, reason = CLAUDE.probe()
        engine.register(info("ready" if good else "degraded", f"Model {CLAUDE.model}." if good else reason))

    engine.on_startup(lambda: threading.Thread(target=probe, name="claude-cli-probe", daemon=True).start())
