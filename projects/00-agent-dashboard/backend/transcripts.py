"""Token counts and subagent metadata from Claude Code's session files.

The transcript format is internal to Claude Code and can change between versions.
Everything that depends on it lives here, and unknown or missing data returns None.
"""

import json
import os
from pathlib import Path


def long_path(path: str | Path) -> str:
    """Session paths can pass Windows' 260-character limit; this prefix lifts it."""
    text = os.path.abspath(path)
    return "\\\\?\\" + text if os.name == "nt" and not text.startswith("\\\\") else text


class TokenCounter:
    """Adds up usage for one transcript, reading only new bytes each time."""

    def __init__(self, path: str | Path):
        self.path = long_path(path)
        self._offset = 0
        self._usage: dict[str, dict] = {}  # a message spans several lines with the same id

    def read(self) -> dict | None:
        try:
            if os.path.getsize(self.path) < self._offset:
                self._offset = 0
                self._usage.clear()
            with open(self.path, "rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
        except OSError:
            return None
        complete = chunk.rfind(b"\n") + 1
        self._offset += complete
        for line in chunk[:complete].splitlines():
            if b'"usage"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message") if isinstance(entry, dict) else None
            if entry.get("type") == "assistant" and isinstance(message, dict) and message.get("usage"):
                self._usage[message.get("id")] = message["usage"]
        if not self._usage:
            return None

        def total(*keys):
            return sum(usage.get(key) or 0 for usage in self._usage.values() for key in keys)

        cached = total("cache_read_input_tokens")
        return {
            "input": total("input_tokens", "cache_creation_input_tokens") + cached,
            "cached": cached,
            "output": total("output_tokens"),
        }


class TranscriptReader:
    def __init__(self):
        self._counters: dict[str, TokenCounter] = {}
        self._meta: dict[str, dict] = {}

    @staticmethod
    def _agent_file(transcript: str, agent_id: str, suffix: str) -> str:
        return os.path.join(os.path.splitext(transcript)[0], "subagents", f"agent-{agent_id}{suffix}")

    def tokens(self, transcript: str, agent_id: str | None = None) -> dict | None:
        path = self._agent_file(transcript, agent_id, ".jsonl") if agent_id else transcript
        return self._counters.setdefault(path, TokenCounter(path)).read()

    def agent_meta(self, transcript: str, agent_id: str) -> dict:
        """Launch details: description, model and the tool call that started the agent."""
        path = self._agent_file(transcript, agent_id, ".meta.json")
        if path not in self._meta:
            try:
                with open(long_path(path), encoding="utf-8") as handle:
                    meta = json.load(handle)
            except (OSError, ValueError):
                return {}  # may not be written yet, so try again next time
            self._meta[path] = meta if isinstance(meta, dict) else {}
        return self._meta[path]
