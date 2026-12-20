"""Claude Code hook: append one compact JSON line per event to data/events.jsonl.

Runs on every tool call, so it uses only the standard library and always exits 0:
a logging problem must never disturb the session being watched. Tool output is never
stored, and inputs are cut to a short summary with obvious credentials masked.
"""

import json
import os
import re
import sys
import time

DATA_DIR = os.environ.get("AGENT_DASHBOARD_DATA") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"
)
MAX_BYTES = 5_000_000
MAX_SUMMARY = 200
LOCK_TIMEOUT_S = 2.0

# The one input field per tool that best says what the call is about.
SUMMARY_FIELDS = ("description", "command", "file_path", "pattern", "query", "url", "skill", "path")

_NAME = r"[\w-]*(?:token|secret|password|passwd|api[_-]?key|authorization)[\w-]*"
# Matches NAME=value, "name": value and --name value, but not plain words like "token counts".
SECRET = re.compile(
    rf"(?i)((?:\b{_NAME}[\"']?\s*[=:]|--{_NAME}\s)\s*(?:bearer\s+)?[\"']?)[^\s\"']+"
    r"|\b(?:sk-|ghp_|github_pat_|xox[bp]-)[\w-]+"
)


def clean(value) -> str:
    text = " ".join(str(value or "").split())
    text = SECRET.sub(lambda m: (m.group(1) or "") + "***", text)
    return text if len(text) <= MAX_SUMMARY else text[: MAX_SUMMARY - 1] + "…"


def build_record(data: dict, now: float) -> dict:
    tool_input = data.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    event = data.get("hook_event_name")
    summary = next((tool_input[k] for k in SUMMARY_FIELDS if tool_input.get(k)), "")
    if event == "UserPromptSubmit":
        summary = data.get("prompt")
    elif event in ("Stop", "SubagentStop"):
        summary = data.get("last_assistant_message")
    elif event in ("PostToolUseFailure", "StopFailure"):
        summary = data.get("error")

    record = {"ts": round(now, 3), "event": event, "summary": clean(summary)}
    for key in ("session_id", "agent_id", "agent_type", "tool_name", "tool_use_id",
                "transcript_path", "duration_ms", "reason"):
        if data.get(key) is not None:
            record[key] = data[key]
    if data.get("tool_name") in ("Agent", "Task"):
        record["subagent_type"] = tool_input.get("subagent_type") or "general-purpose"
    return record


def lock(handle) -> None:
    """Windows appends are not atomic, so parallel hooks take a lock before writing."""
    if os.name != "nt":
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX)
        return
    import msvcrt
    deadline = time.monotonic() + LOCK_TIMEOUT_S
    while True:
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.01)


def append(record: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "events.jsonl")
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(os.path.join(DATA_DIR, "events.lock"), "a+b") as handle:
        lock(handle)  # released when the handle closes
        if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
            os.replace(path, os.path.join(DATA_DIR, "events.old.jsonl"))
        with open(path, "ab") as log:
            log.write(line.encode("utf-8"))


def main() -> None:
    now = time.time()
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        # Claude Code's own helper agents also fire SubagentStop, with an empty type.
        if data.get("hook_event_name") == "SubagentStop" and not data.get("agent_type"):
            return
        append(build_record(data, now))
    except Exception:
        pass


if __name__ == "__main__":
    main()
