"""In-process tests of the MCP tools, plus one real stdio round trip."""

import asyncio
import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

import server

PROJECT = Path(__file__).parents[1]
CLEAN = "G21 G90\nG0 X0 Y0 Z50\nM30\n"


def call(tool: str, target=server.mcp, **arguments):
    async def run():
        async with Client(target) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def data(tool: str, **arguments) -> dict:
    result = call(tool, **arguments)
    assert not result.is_error, result.content[0].text
    return result.structured_content


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A G-code folder with a file next to it that must stay unreachable."""
    allowed = tmp_path / "nc"
    allowed.mkdir()
    (allowed / "part.nc").write_text(CLEAN)
    (tmp_path / "secret.nc").write_text(CLEAN)
    monkeypatch.setenv("GCODE_DIR", str(allowed))
    return allowed


@pytest.fixture
def examples(monkeypatch):
    monkeypatch.delenv("GCODE_DIR", raising=False)


def test_tool_list():
    async def run():
        async with Client(server.mcp) as client:
            return [tool.name for tool in (await client.list_tools()).tools]

    assert asyncio.run(run()) == ["analyze_program", "list_risks", "list_tool_changes"]


def test_clean_example_has_no_risks_but_says_it_is_partial(examples):
    result = data("analyze_program", file="clean_plate.nc")
    assert result["risks"]["total"] == 0 and result["risks"]["unchecked_expected"]["total"] > 0
    assert "not a clean result" in result["risks"]["summary"]
    assert result["time"]["summary"].startswith("at least ")
    assert not result["complete"]
    assert set(result["time"]["timed_s_per_tool"]) == {"T1", "T2"}


def test_risky_example_finds_every_deliberate_mistake(examples):
    risks = data("list_risks", file="risky_plate.nc", limit=100)["risks"]["items"]
    assert [(r["line"], r["code"]) for r in risks] == [
        (5, "spindle_limit"),
        (9, "rapid_below_clearance"),
        (11, "rapid_into_stock"),
        (13, "spindle_off"),
        (18, "feed_limit"),
        (18, "no_g43"),
        (20, "h_mismatch"),
        (21, "travel_limit"),
    ]


def test_paging(examples):
    first = data("list_risks", file="risky_plate.nc", limit=3)["risks"]
    assert (first["total"], len(first["items"]), first["next_offset"]) == (8, 3, 3)
    last = data("list_risks", file="risky_plate.nc", offset=6, limit=3)["risks"]
    assert len(last["items"]) == 2 and last["next_offset"] is None
    assert call("list_risks", file="risky_plate.nc", limit=1000).is_error


def test_tool_changes(examples):
    result = data("list_tool_changes", file="clean_plate.nc")
    assert result["complete"] and result["tool_change_s"] == 12
    assert result["changes"]["items"] == [
        {"line": 5, "tool": 1, "previous": None},
        {"line": 23, "tool": 2, "previous": 1},
    ]


def test_uninterpreted_code_is_not_called_a_lower_bound(folder):
    (folder / "comp.nc").write_text("G21 G90\nG41 D1\nM30\n")
    result = data("analyze_program", file="comp.nc")
    assert "NOT the program time" in result["time"]["summary"]
    assert data("list_tool_changes", file="comp.nc")["summary"].startswith("at least 0")


def test_long_lists_are_cut_with_totals(folder):
    (folder / "many.nc").write_text("G21 G90\n" + "E1\n" * 50 + "M30\n")
    issues = data("analyze_program", file="many.nc")["issues"]
    assert issues["total"] == 51 and issues["groups"][0]["count"] == 50  # plus no_moves
    assert len(issues["groups"][0]["first_lines"]) == 10


def test_subfolder_and_own_profile(folder):
    (folder / "jobs").mkdir()
    (folder / "jobs" / "a.TAP").write_text(CLEAN)
    (folder / "machine.json").write_text((PROJECT / "machine_example.json").read_text())
    assert data("analyze_program", file="jobs/a.TAP", profile="machine.json")


def assert_rejected(folder, message: str, **arguments):
    result = call("analyze_program", **arguments)
    text = result.content[0].text
    assert result.is_error and message in text
    assert str(folder.parent) not in text and str(PROJECT) not in text


@pytest.mark.parametrize(
    "name, message",
    [
        ("../secret.nc", "relative"),
        ("..\\secret.nc", "relative"),
        ("sub/../../secret.nc", "relative"),
        ("/secret.nc", "relative"),
        ("\\\\host\\share\\secret.nc", "relative"),
        ("C:secret.nc", "relative"),
        ("part.nc:stream.nc", "relative"),
        ("", "relative"),
        ("part.py", "File type not allowed"),
        ("missing.nc", "File not found"),
    ],
)
def test_rejected_names(folder, name, message):
    assert_rejected(folder, message, file=name)


def test_absolute_path_is_rejected_even_inside_the_folder(folder):
    assert_rejected(folder, "relative", file=str(folder / "part.nc"))


@pytest.mark.parametrize("profile", ["../secret.json", "part.nc"])
def test_profile_path_is_checked_too(folder, profile):
    assert call("analyze_program", file="part.nc", profile=profile).is_error


def test_invalid_profile_message(folder):
    (folder / "bad.json").write_text("{}")
    assert_rejected(folder, "missing", file="part.nc", profile="bad.json")


def test_link_out_of_the_folder(folder):
    outside = folder.parent / "outside"
    outside.mkdir()
    (outside / "x.nc").write_text(CLEAN)
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(outside), str(folder / "link"))  # needs no admin rights
    else:
        os.symlink(outside, folder / "link")
    assert_rejected(folder, "outside", file="link/x.nc")


def test_file_symlink_out_of_the_folder(folder):
    try:
        os.symlink(folder.parent / "secret.nc", folder / "link.nc")
    except OSError:
        pytest.skip("creating file symlinks needs extra rights on Windows")
    assert_rejected(folder, "outside", file="link.nc")


def test_size_cap(folder, monkeypatch):
    monkeypatch.setattr(server, "MAX_BYTES", 10)
    assert_rejected(folder, "larger than", file="part.nc")


def test_real_stdio():
    parameters = StdioServerParameters(command=sys.executable, args=[str(PROJECT / "server.py")])
    result = call("list_tool_changes", target=parameters, file="clean_plate.nc")
    assert not result.is_error and result.structured_content["changes"]["total"] == 2
