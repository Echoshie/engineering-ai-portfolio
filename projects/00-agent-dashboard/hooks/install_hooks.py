"""Add or remove the dashboard hooks in this repo's .claude/settings.local.json.

    python hooks/install_hooks.py
    python hooks/install_hooks.py --uninstall
"""

import argparse
import json
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "log_event.py"
SETTINGS = Path(__file__).resolve().parents[3] / ".claude" / "settings.local.json"

# Frequent events run in the background so they never slow Claude down.
ASYNC_EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
                "PostToolUseFailure", "SubagentStart")
# These can be the last thing a session does, so Claude Code waits for them.
SYNC_EVENTS = ("SubagentStop", "Stop", "StopFailure", "Interrupt", "SessionEnd")


def is_ours(hook: dict) -> bool:
    return any(str(arg).endswith("log_event.py") for arg in hook.get("args", []))


def without_ours(settings: dict) -> dict:
    hooks = {}
    for event, groups in settings.get("hooks", {}).items():
        kept = []
        for group in groups:
            rest = [h for h in group.get("hooks", []) if not is_ours(h)]
            if rest:
                kept.append({**group, "hooks": rest})
        if kept:
            hooks[event] = kept
    result = {k: v for k, v in settings.items() if k != "hooks"}
    if hooks:
        result["hooks"] = hooks
    return result


def with_ours(settings: dict, python: str) -> dict:
    result = without_ours(settings)
    hooks = result.setdefault("hooks", {})
    for event in ASYNC_EVENTS + SYNC_EVENTS:
        hook = {"type": "command", "command": python, "args": ["-I", "-S", str(SCRIPT)], "timeout": 5}
        if event in ASYNC_EVENTS:
            hook["async"] = True
        hooks.setdefault(event, []).append({"hooks": [hook]})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()

    settings = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    # The base interpreter starts faster than the venv launcher and survives venv rebuilds.
    python = getattr(sys, "_base_executable", None) or sys.executable
    settings = without_ours(settings) if args.uninstall else with_ours(settings, python)
    SETTINGS.parent.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(f"{'Removed hooks from' if args.uninstall else 'Installed hooks in'} {SETTINGS}")


if __name__ == "__main__":
    main()
