"""Talk to one agent through headless Claude Code (`claude -p`).

Each message is a real Claude run and counts toward the user's plan limits.
"""

import asyncio
import json
import os
import shutil
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

MAX_TURNS = 10
MAX_LINE_BYTES = 32 * 1024 * 1024  # one stream-json line can hold a whole file


def build_command(claude: str, agent: str | None, session_id: str | None, model: str | None) -> list[str]:
    """The message itself goes through stdin, so it can never be read as a flag."""
    command = [
        claude, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
        "--max-turns", str(MAX_TURNS),
        # Nobody can answer a permission prompt here, so anything that needs one is denied.
        "--permission-mode", "default",
    ]
    if agent:
        command += ["--agent", agent]
    if model:
        command += ["--model", model]
    if session_id:
        command += ["--resume", session_id]
    return command


def translate(message: dict) -> list[dict]:
    """Map one stream-json message to the few event types the page needs."""
    kind = message.get("type")
    if kind == "system" and message.get("subtype") == "init":
        return [{"type": "session", "session_id": message.get("session_id"), "model": message.get("model")}]
    if kind == "result":
        usage = message.get("usage") or {}
        failed = bool(message.get("is_error")) or message.get("subtype") != "success"
        return [{
            "type": "done",
            "error": str(message.get("result") or message.get("subtype")) if failed else None,
            "input": sum(usage.get(k) or 0 for k in
                         ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            "output": usage.get("output_tokens") or 0,
            "denied": sorted({d.get("tool_name", "") for d in message.get("permission_denials") or []}),
        }]
    if message.get("parent_tool_use_id"):
        return []  # subagent activity is already visible in the tree
    if kind == "stream_event":
        event = message.get("event") or {}
        delta = event.get("delta") or {}
        if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
            return [{"type": "text", "text": delta.get("text", "")}]
    if kind == "assistant":
        blocks = (message.get("message") or {}).get("content") or []
        return [{"type": "tool", "name": b.get("name")} for b in blocks if b.get("type") == "tool_use"]
    return []


def kill_tree(pid: int) -> None:
    """Claude may have started its own child processes, so end them too."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, check=False)
    else:
        os.killpg(pid, 9)


async def run(command: list[str], message: str, cwd: Path, stop: asyncio.Event) -> AsyncIterator[dict]:
    """Yield events until Claude exits. Setting `stop` or closing the generator kills Claude."""
    process = await asyncio.create_subprocess_exec(
        *command, cwd=cwd, limit=MAX_LINE_BYTES, start_new_session=os.name != "nt",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    stderr = asyncio.create_task(process.stderr.read())

    async def kill_on_stop():
        await stop.wait()
        kill_tree(process.pid)

    stopper = asyncio.create_task(kill_on_stop())
    finished = False
    try:
        process.stdin.write(message.encode("utf-8"))
        process.stdin.close()
        async for line in process.stdout:
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            for event in translate(parsed) if isinstance(parsed, dict) else []:
                finished = finished or event["type"] == "done"
                yield event
        await process.wait()
        if not finished and not stop.is_set():
            detail = (await stderr).decode("utf-8", "replace").strip()
            yield {"type": "done", "error": detail[-500:] or f"Claude exited with code {process.returncode}",
                   "input": 0, "output": 0, "denied": []}
    finally:
        if process.returncode is None:
            kill_tree(process.pid)
        stderr.cancel()
        stopper.cancel()


def find_claude() -> str | None:
    return shutil.which("claude")
