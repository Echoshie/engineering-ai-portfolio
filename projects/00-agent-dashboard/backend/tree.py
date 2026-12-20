"""Turn the flat event log into sessions with nested agents."""

import time

from .transcripts import TranscriptReader

MAX_SESSIONS = 10
QUIET_AFTER_S = 15 * 60  # a killed session sends no final event


def _node(agent_id, name, event) -> dict:
    return {
        "id": agent_id, "name": name, "status": "idle", "task": "", "current": None,
        "tool_calls": 0, "started": event["ts"], "last": event["ts"],
        "model": None, "tokens": None, "children": [],
    }


def _apply(node: dict, event: dict, open_calls: dict) -> None:
    """Update one node.

    Background hooks can land slightly out of order. Only events that start work set
    'running', so a late PostToolUse cannot reopen a finished node.
    """
    kind = event["event"]
    node["last"] = max(node["last"], event["ts"])
    if kind in ("UserPromptSubmit", "SubagentStart"):
        node["status"] = "running"
        if kind == "UserPromptSubmit":
            node["task"] = event.get("summary", "")
    elif kind == "PreToolUse":
        node["status"] = "running"
        node["tool_calls"] += 1
        open_calls[event.get("tool_use_id")] = event
    elif kind in ("Stop", "SubagentStop"):
        node["status"] = "done"
    elif kind == "StopFailure":
        node["status"] = "failed"
    elif kind == "Interrupt":
        node["status"] = "stopped"


def build_tree(events: list[dict], reader: TranscriptReader, now: float | None = None) -> list[dict]:
    now = now or time.time()
    by_session: dict[str, list[dict]] = {}
    for event in sorted(events, key=lambda e: e.get("ts", 0)):
        if event.get("session_id") and event.get("ts"):
            by_session.setdefault(event["session_id"], []).append(event)
    recent = sorted(by_session.items(), key=lambda item: item[1][-1]["ts"], reverse=True)
    return [_build_session(sid, evts, reader, now) for sid, evts in recent[:MAX_SESSIONS]]


def _build_session(session_id: str, events: list[dict], reader: TranscriptReader, now: float) -> dict:
    root = _node(session_id, "main", events[0])
    agents: dict[str, dict] = {}
    open_calls: dict[str, dict] = {}
    finished_calls: dict[str, str] = {}
    launched_by: dict[str, str | None] = {}  # Agent tool call -> agent that made the call
    transcript = next((e["transcript_path"] for e in events if e.get("transcript_path")), None)
    ended = False

    for event in events:
        agent_id = event.get("agent_id")
        if agent_id:
            node = agents.setdefault(agent_id, _node(agent_id, event.get("agent_type") or "agent", event))
        else:
            node = root
            if event.get("agent_type"):
                root["name"] = event["agent_type"]  # session started with --agent
        _apply(node, event, open_calls)
        call = event.get("tool_use_id")
        if event["event"] == "PreToolUse" and event.get("subagent_type"):
            launched_by[call] = agent_id
        elif event["event"].startswith("PostToolUse"):
            finished_calls[call] = event["event"]
        elif event["event"] == "SessionEnd":
            ended = True
        elif event["event"] in ("SessionStart", "UserPromptSubmit"):
            ended = False

    for agent_id, node in agents.items():
        meta = reader.agent_meta(transcript, agent_id) if transcript else {}
        node["task"] = meta.get("description") or ""
        node["model"] = meta.get("model")
        launch = meta.get("toolUseId")
        if finished_calls.get(launch) == "PostToolUseFailure":
            node["status"] = "failed"
        parent = agents.get(launched_by.get(launch))
        (parent if parent and parent is not node else root)["children"].append(node)

    for node in (root, *agents.values()):
        if transcript:
            node["tokens"] = reader.tokens(transcript, None if node is root else node["id"])
        if node["status"] == "running":
            if ended:
                node["status"] = "stopped"
            elif now - max(n["last"] for n in (root, *agents.values())) > QUIET_AFTER_S:
                node["status"] = "quiet"
    for call, event in open_calls.items():
        node = agents.get(event.get("agent_id"), root)
        if call not in finished_calls and node["status"] == "running":
            node["current"] = {"tool": event.get("tool_name"), "summary": event.get("summary", "")}
    root["ended"] = ended
    return root
