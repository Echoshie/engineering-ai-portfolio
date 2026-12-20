from fastapi.testclient import TestClient

from backend.agents import list_agents
from backend.main import app


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_reads_both_tool_formats_and_defaults(tmp_path):
    folder = tmp_path / "repo/.claude/agents"
    write(folder / "a.md", "---\nname: alpha\ndescription: d\ntools: Read, Grep\nmodel: sonnet\n---\nprompt")
    write(folder / "b.md", "---\nname: beta\ndescription: d\ntools:\n  - Bash\n---\nprompt")
    write(folder / "c.md", "---\nname: gamma\ndescription: d\n---\nprompt")
    result = {a["name"]: a for a in list_agents(tmp_path / "repo", tmp_path / "home")}
    assert result["alpha"]["tools"] == ["Read", "Grep"]
    assert result["alpha"]["model"] == "sonnet"
    assert result["beta"]["tools"] == ["Bash"]
    assert result["gamma"]["tools"] is None
    assert result["gamma"]["model"] == "inherit"


def test_project_agent_wins_and_broken_file_is_reported(tmp_path):
    write(tmp_path / "repo/.claude/agents/x.md", "---\nname: x\ndescription: project\n---\n")
    write(tmp_path / "home/agents/x.md", "---\nname: x\ndescription: user\n---\n")
    write(tmp_path / "home/agents/bad.md", "no frontmatter")
    result = {a["name"]: a for a in list_agents(tmp_path / "repo", tmp_path / "home")}
    assert result["x"]["description"] == "project"
    assert result["bad"]["error"]


def test_only_local_same_origin_requests():
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    assert client.get("/api/agents").status_code == 200
    assert client.get("/api/agents", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/agents", headers={"Host": "evil.example"}).status_code == 403
