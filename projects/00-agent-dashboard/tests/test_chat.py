import asyncio
import sys

import pytest
from fastapi.testclient import TestClient

from backend import chat
from backend.main import app

FAKE = """
import json, sys
text = sys.stdin.buffer.read().decode("utf-8")
print(json.dumps({"type": "system", "subtype": "init", "session_id": "s", "model": "m"}))
print("not json")
delta = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}
print(json.dumps({"type": "stream_event", "event": delta}))
print(json.dumps({"type": "result", "subtype": "success", "usage": {"input_tokens": 3, "output_tokens": 2},
                  "permission_denials": [{"tool_name": "Write"}]}))
"""


def collect(script, message, cwd):
    async def go():
        return [e async for e in chat.run([sys.executable, "-c", script], message, cwd, asyncio.Event())]
    return asyncio.run(go())


def test_streams_text_and_reports_denied_tools(tmp_path):
    events = collect(FAKE, "ğüş", tmp_path)
    assert [e["type"] for e in events] == ["session", "text", "done"]
    assert events[1]["text"] == "ğüş"
    assert events[2]["denied"] == ["Write"] and events[2]["error"] is None


def test_crash_shows_stderr(tmp_path):
    [event] = collect("import sys; sys.exit('login needed')", "hi", tmp_path)
    assert event["type"] == "done" and "login needed" in event["error"]


def test_closing_the_stream_kills_the_process(tmp_path):
    script = FAKE + "\nimport time; sys.stdout.flush(); time.sleep(60)"

    async def go():
        events = chat.run([sys.executable, "-c", script], "hi", tmp_path, asyncio.Event())
        await anext(events)
        await events.aclose()
    asyncio.run(asyncio.wait_for(go(), timeout=10))


def test_stop_ends_the_stream_without_an_error(tmp_path):
    script = FAKE.replace('"result"', '"x"') + "\nimport time; sys.stdout.flush(); time.sleep(60)"

    async def go():
        stop = asyncio.Event()
        seen = []
        async for event in chat.run([sys.executable, "-c", script], "hi", tmp_path, stop):
            seen.append(event["type"])
            stop.set()
        return seen
    assert asyncio.run(asyncio.wait_for(go(), timeout=10)) == ["session", "text"]


def test_message_is_never_an_argument():
    command = chat.build_command("claude", "coder", "id", "haiku")
    assert command[command.index("--agent") + 1] == "coder"
    assert "bypassPermissions" not in command


def test_rejects_bad_requests():
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    post = lambda **body: client.post("/api/chat", json={"message": "hi", **body}).status_code
    assert post(agent="nobody") == 404
    assert post(agent="main", session_id="--help") == 422
    assert post(agent="main", model="--help") == 422


@pytest.mark.parametrize("talking", [False, True], ids=["silent", "talking"])
def test_client_disconnect_stops_claude(tmp_path, monkeypatch, talking):
    """Uses a real server, because the in-process test client does not model disconnects."""
    import http.client
    import json
    import socket
    import threading
    import time

    import uvicorn

    from backend import main

    heartbeat = tmp_path / "heartbeat"
    script = FAKE + (
        "\nimport time; sys.stdout.flush()"
        "\nwhile True:"
        f"\n  open({str(heartbeat)!r}, 'a').write('x'); time.sleep(0.01)"
        + ("\n  print(json.dumps({'type': 'stream_event', 'event': delta}), flush=True)" if talking else "")
    )
    monkeypatch.setattr(chat, "find_claude", lambda: "claude")
    monkeypatch.setattr(chat, "build_command", lambda *_: [sys.executable, "-c", script.replace('"result"', '"x"')])
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error",
                                           timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.05)
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("POST", "/api/chat", json.dumps({"agent": "main", "message": "hi"}),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        assert b"session" in response.readline()
        response.close()
        connection.close()
        deadline = time.monotonic() + 5
        while main.chat_running and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not main.chat_running
        size = heartbeat.stat().st_size if heartbeat.exists() else 0
        time.sleep(0.4)
        assert (heartbeat.stat().st_size if heartbeat.exists() else 0) == size, "process still alive"
        assert main.event_log.events[-1]["event"] == "Interrupt"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
