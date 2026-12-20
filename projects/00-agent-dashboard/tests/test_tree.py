import json

from backend.transcripts import TokenCounter, TranscriptReader
from backend.tree import build_tree

SID = "s1"


def make_session(tmp_path):
    """main -> outer -> inner, the same shape as a real nested run."""
    folder = tmp_path / SID / "subagents"
    folder.mkdir(parents=True)
    for agent, call, text in (("outer", "t1", "Outer task"), ("inner", "t2", "Inner task")):
        (folder / f"agent-{agent}.meta.json").write_text(
            json.dumps({"description": text, "model": "haiku", "toolUseId": call}), encoding="utf-8")
    transcript = str(tmp_path / f"{SID}.jsonl")

    def event(ts, kind, **extra):
        return {"ts": ts, "event": kind, "session_id": SID, "transcript_path": transcript, "summary": "", **extra}

    outer = {"agent_id": "outer", "agent_type": "coder"}
    inner = {"agent_id": "inner", "agent_type": "reviewer"}
    return [
        event(1, "UserPromptSubmit", summary="Do it"),
        event(2, "PreToolUse", tool_name="Agent", tool_use_id="t1", subagent_type="coder"),
        event(3, "SubagentStart", **outer),
        event(4, "PreToolUse", tool_name="Agent", tool_use_id="t2", subagent_type="reviewer", **outer),
        event(5, "SubagentStart", **inner),
        event(6, "PreToolUse", tool_name="Read", tool_use_id="t3", **inner),
    ], event, outer, inner


def test_nesting_and_current_tool(tmp_path):
    events, *_ = make_session(tmp_path)
    [main] = build_tree(events, TranscriptReader(), now=7)
    [outer] = main["children"]
    [inner] = outer["children"]
    assert (main["task"], outer["task"], inner["task"]) == ("Do it", "Outer task", "Inner task")
    assert inner["status"] == "running"
    assert inner["current"]["tool"] == "Read"


def test_final_states(tmp_path):
    events, event, outer, inner = make_session(tmp_path)
    events += [
        event(8, "SubagentStop", **inner),
        event(8.1, "PostToolUse", tool_name="Read", tool_use_id="t3", **inner),  # late hook
        event(9, "PostToolUseFailure", tool_name="Agent", tool_use_id="t1"),
        event(10, "Stop"),
    ]
    [main] = build_tree(events, TranscriptReader(), now=11)
    assert main["status"] == "done"
    assert main["children"][0]["status"] == "failed"
    assert main["children"][0]["children"][0]["status"] == "done"


def test_killed_or_ended_session_is_not_shown_as_running(tmp_path):
    events, event, *_ = make_session(tmp_path)
    assert build_tree(events, TranscriptReader(), now=10_000)[0]["status"] == "quiet"
    events.append(event(8, "SessionEnd"))
    assert build_tree(events, TranscriptReader(), now=9)[0]["status"] == "stopped"


def test_tokens_count_each_message_once(tmp_path):
    path = tmp_path / "t.jsonl"
    usage = {"input_tokens": 1, "cache_creation_input_tokens": 2, "cache_read_input_tokens": 7, "output_tokens": 5}
    line = json.dumps({"type": "assistant", "message": {"id": "m1", "usage": usage}}) + "\n"
    path.write_text(line + line, encoding="utf-8")
    counter = TokenCounter(path)
    assert counter.read() == {"input": 10, "cached": 7, "output": 5}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line.replace("m1", "m2"))
    assert counter.read() == {"input": 20, "cached": 14, "output": 10}
    assert TokenCounter(tmp_path / "missing.jsonl").read() is None
