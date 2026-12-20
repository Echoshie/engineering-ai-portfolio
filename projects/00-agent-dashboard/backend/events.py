"""Follow the JSON Lines file written by the hook."""

import json
from collections import deque
from pathlib import Path

KEEP_EVENTS = 5000


class EventLog:
    """Reads only the bytes added since the last poll."""

    def __init__(self, path: Path):
        self.path = path
        self.events: deque[dict] = deque(maxlen=KEEP_EVENTS)
        self.total = 0
        self._offset = 0

    def poll(self) -> int:
        """Load new events and return how many were added."""
        try:
            size = self.path.stat().st_size
            if size < self._offset:  # the hook rotated the file
                self._offset = 0
            if size == self._offset:
                return 0
            with self.path.open("rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
        except FileNotFoundError:
            return 0

        complete = chunk.rfind(b"\n") + 1  # a half-written line waits for the next poll
        self._offset += complete
        added = 0
        for line in chunk[:complete].splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("event"):
                self.events.append(event)
                added += 1
        self.total += added
        return added

    def add(self, event: dict) -> None:
        """Add an event the hooks cannot report, such as a chat killed from the dashboard."""
        self.events.append(event)
        self.total += 1

    def since(self, total: int) -> list[dict]:
        """Events added after the log held `total` events."""
        new = min(self.total - total, len(self.events))
        return list(self.events)[-new:] if new > 0 else []
