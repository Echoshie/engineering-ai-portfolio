import json
import os
import subprocess
import sys
from pathlib import Path

from backend.events import EventLog
from hooks import install_hooks
from hooks.log_event import build_record, clean

SCRIPT = Path(__file__).resolve().parents[1] / "hooks" / "log_event.py"


def start_hook(payload, data_dir):
    env = {**os.environ, "AGENT_DASHBOARD_DATA": str(data_dir)}
    process = subprocess.Popen([sys.executable, str(SCRIPT)], stdin=subprocess.PIPE, env=env)
    process.stdin.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
    process.stdin.close()
    return process


def test_parallel_hooks_lose_no_events(tmp_path):
    running = [
        start_hook({"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_use_id": str(i)}, tmp_path)
        for i in range(20)
    ]
    assert [p.wait() for p in running] == [0] * 20
    log = EventLog(tmp_path / "events.jsonl")
    assert log.poll() == 20
    assert {e["tool_use_id"] for e in log.events} == {str(i) for i in range(20)}


def test_hook_never_fails_on_bad_input(tmp_path):
    assert start_hook(b"not json", tmp_path).wait() == 0
    assert not (tmp_path / "events.jsonl").exists()


def test_record_masks_secrets_and_drops_output():
    record = build_record({
        "hook_event_name": "PostToolUse", "tool_name": "Bash",
        "tool_input": {"command": "API_KEY=abc123 run"}, "tool_response": {"stdout": "private"},
    }, 1.0)
    assert record["summary"] == "API_KEY=*** run"
    assert "private" not in json.dumps(record)
    assert clean("curl -H 'Authorization: Bearer xyz'") == "curl -H 'Authorization: Bearer ***'"
    assert clean("tool --api-key abc") == "tool --api-key ***"
    assert clean('{"password": "abc"}') == '{"password": "***"}'
    assert clean("show token counts") == "show token counts"
    assert clean("use sk-ant-123 now") == "use *** now"


def test_log_waits_for_full_lines_and_survives_rotation(tmp_path):
    path = tmp_path / "events.jsonl"
    log = EventLog(path)
    path.write_bytes(b'{"event":"Stop"}\n{"event":"St')
    assert log.poll() == 1
    with path.open("ab") as handle:
        handle.write(b'op"}\n')
    assert log.poll() == 1
    path.write_bytes(b'{"event":"New"}\n')
    assert log.poll() == 1
    assert [e["event"] for e in log.since(2)] == ["New"]


def test_install_is_repeatable_and_keeps_other_settings():
    other = {"hooks": [{"type": "command", "command": "mine"}]}
    before = {"permissions": {"allow": ["Read"]}, "hooks": {"Stop": [other]}}
    once = install_hooks.with_ours(before, "python")
    assert install_hooks.with_ours(once, "python") == once
    assert other in once["hooks"]["Stop"]
    assert install_hooks.without_ours(once) == before
