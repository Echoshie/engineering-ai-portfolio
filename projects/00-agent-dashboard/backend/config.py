"""Paths and limits shared by all backend modules."""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(os.environ.get("AGENT_DASHBOARD_REPO", PROJECT_DIR.parents[1])).resolve()
CLAUDE_HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
FRONTEND_DIR = PROJECT_DIR / "frontend"

HOST = "127.0.0.1"
PORT = int(os.environ.get("AGENT_DASHBOARD_PORT", "8765"))

DATA_DIR = Path(os.environ.get("AGENT_DASHBOARD_DATA", PROJECT_DIR / "data"))
EVENTS_FILE = DATA_DIR / "events.jsonl"
UPLOADS_DIR = DATA_DIR / "uploads"
