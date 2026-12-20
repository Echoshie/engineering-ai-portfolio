"""Read Claude Code subagent definitions from Markdown frontmatter."""

from pathlib import Path

import yaml


def _as_list(value) -> list[str] | None:
    """Tools may be a comma-separated string or a YAML list. None means 'inherits all'."""
    if value is None:
        return None
    items = value if isinstance(value, list) else str(value).split(",")
    return [str(item).strip() for item in items if str(item).strip()]


def parse_agent(path: Path, scope: str) -> dict:
    agent = {
        "name": path.stem,
        "description": "",
        "model": "inherit",
        "tools": None,
        "scope": scope,
        "file": path.name,
        "error": None,
    }
    try:
        text = path.read_text(encoding="utf-8-sig")
        parts = text.split("---", 2)
        if len(parts) < 3 or parts[0].strip():
            raise ValueError("missing frontmatter")
        meta = yaml.safe_load(parts[1])
        if not isinstance(meta, dict) or not meta.get("name"):
            raise ValueError("frontmatter has no name")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        agent["error"] = str(exc).splitlines()[0]
        return agent

    agent["name"] = str(meta["name"])
    agent["description"] = str(meta.get("description") or "")
    agent["model"] = str(meta.get("model") or "inherit")
    agent["tools"] = _as_list(meta.get("tools"))
    return agent


def list_agents(repo_root: Path, claude_home: Path) -> list[dict]:
    """Return project and user agents. A project agent hides a user agent of the same name."""
    found: dict[str, dict] = {}
    for scope, folder in (("project", repo_root / ".claude"), ("user", claude_home)):
        for path in sorted((folder / "agents").rglob("*.md")):
            agent = parse_agent(path, scope)
            found.setdefault(agent["name"], agent)
    return list(found.values())
