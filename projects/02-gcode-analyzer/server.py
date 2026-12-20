"""MCP server (stdio) for the G-code analyzer. Never print to stdout: it carries the protocol.

NC files and profiles are read only from the GCODE_DIR folder (default: examples/).
"""

import json
import os
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from interpreter import interpret
from machine import Machine, load_machine, parse_machine
from model import Program, ToolChange
from risks import RiskReport, check_risks
from timing import TimeEstimate, estimate_time

HERE = Path(__file__).resolve().parent
NC_SUFFIXES = {".nc", ".tap", ".gcode", ".ngc", ".txt"}
MAX_BYTES = 2_000_000
MAX_LINES_SHOWN = 10
MAX_GROUPS = 10
MAX_MESSAGE = 120  # messages can quote file content
# Issues that only leave moves out of the estimate: the timed part is still a lower bound.
MISSING_MOVES = {
    "unknown_position", "no_feed", "bad_arc", "unsupported_plane", "no_moves", "no_program_end",
}
# Of those, the ones that cannot hide a tool change.
KEEPS_TOOL_CHANGES = MISSING_MOVES - {"no_moves", "no_program_end"}

Offset = Annotated[int, Field(ge=0, description="Number of entries to skip")]
Limit = Annotated[int, Field(ge=1, le=100, description="Maximum entries to return")]

mcp = MCPServer(
    "gcode-analyzer",
    instructions="Analyzes 3-axis milling G-code. Results can be partial: always report what "
    "was not timed or not checked. File names are relative to the server's G-code folder.",
    log_level="WARNING",
)


def read_file(name: str, suffixes: set[str]) -> str:
    """Read a text file inside GCODE_DIR. Error messages never contain absolute paths."""
    windows = PureWindowsPath(name)
    # ':' also blocks drive-relative names and NTFS alternate data streams.
    if not name or "\0" in name or ":" in name or windows.anchor or ".." in windows.parts:
        raise ToolError("Give a file name relative to the G-code folder, without '..' or a drive")
    allowed = ", ".join(sorted(suffixes))
    if windows.suffix.lower() not in suffixes:
        raise ToolError(f"File type not allowed. Allowed: {allowed}")
    try:
        folder = Path(os.environ.get("GCODE_DIR") or HERE / "examples").resolve(strict=True)
    except OSError:
        raise ToolError("The G-code folder (GCODE_DIR) does not exist") from None
    try:
        path = (folder / name).resolve(strict=True)  # follows symlinks and junctions
        if not path.is_relative_to(folder) or path.suffix.lower() not in suffixes:
            raise ToolError("File is outside the G-code folder or links to a disallowed type")
        if not path.is_file():
            raise ToolError(f"Not a file: {name}")
        with path.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
    except FileNotFoundError:
        raise ToolError(f"File not found in the G-code folder: {name}") from None
    except OSError:
        raise ToolError(f"Cannot read file: {name}") from None
    if len(data) > MAX_BYTES:
        raise ToolError(f"File is larger than {MAX_BYTES} bytes")
    return data.decode("utf-8-sig", errors="replace")


def get_machine(profile: str | None) -> Machine:
    if profile is None:
        return load_machine(HERE / "machine_example.json")
    text = read_file(profile, {".json"})
    try:
        return parse_machine(json.loads(text))
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ToolError(f"Invalid machine profile: {str(exc)[:MAX_MESSAGE]}") from None


def load_program(file: str) -> Program:
    return interpret(read_file(file, NC_SUFFIXES))


def page(items: list, offset: int, limit: int) -> dict[str, Any]:
    end = offset + limit
    return {
        "total": len(items),
        "offset": offset,
        "items": items[offset:end],
        "next_offset": end if end < len(items) else None,
    }


def grouped(entries: list[tuple[dict, int]]) -> dict[str, Any]:
    """Merge identical (fields, line) entries. Long lists are cut, with full counts."""
    groups: dict[tuple, list[int]] = {}
    for fields, line in entries:
        groups.setdefault(tuple(fields.items()), []).append(line)
    return {
        "total": len(entries),
        "groups": [
            dict(key) | {"count": len(lines), "first_lines": lines[:MAX_LINES_SHOWN]}
            for key, lines in list(groups.items())[:MAX_GROUPS]
        ],
        "groups_not_shown": max(len(groups) - MAX_GROUPS, 0),
    }


def only_issues(program: Program, codes: set[str]) -> bool:
    return all(i.code in codes for i in program.issues if i.incomplete)


def time_summary(program: Program, time: TimeEstimate) -> str:
    seconds, missing = f"{time.timed_s:.1f} s", len(time.untimed)
    if time.complete:
        text = f"{seconds} (no acceleration model, the real cycle is longer)"
    elif not only_issues(program, MISSING_MOVES):
        text = (
            f"partial estimate {seconds}, NOT the program time: parts of the program were not "
            f"interpreted, {missing} known moves not timed"
        )
    elif not program.moves:
        text = f"no moves found, {seconds} of dwells and tool changes is not a program time"
    else:
        text = f"at least {seconds}, {missing} moves not timed"
    if any(i.code == "no_program_end" for i in program.issues):
        text += "; no M2/M30, the file may be cut off"
    if program.block_skipped:
        text += "; timed with the / (block delete) lines run, skipping them can change it"
    if time.program_stops:
        text += f"; waiting at {time.program_stops} program stops not included"
    return text


def risk_summary(program: Program, report: RiskReport) -> str:
    found = f"{len(report.risks)} risks found" if report.risks else "no risks found"
    if report.complete:
        return f"{found} (point tool, stock not updated during cutting)"
    gaps = []
    if report.unchecked:
        expected = sum(u.expected for u in report.unchecked)
        gaps.append(
            f"{len(report.unchecked)} checks could not be done ({expected} expected from the "
            f"unknown start or Z after M6, {len(report.unchecked) - expected} other)"
        )
    if program.incomplete or (program.block_skipped and program.block_skipped.incomplete):
        gaps.append("the program is not fully covered (see issues)")
    return f"{found} in what could be checked, but {' and '.join(gaps)}: not a clean result"


@mcp.tool()
def analyze_program(file: str, profile: str | None = None) -> dict[str, Any]:
    """Machining time breakdown, time per tool and counts of risks, issues and gaps.

    file: NC file name in the G-code folder. profile: machine JSON in the same folder
    (default: the illustrative example profile). Use list_risks for the findings.
    """
    machine = get_machine(profile)
    program = load_program(file)
    time = estimate_time(program, machine)
    report = check_risks(program, machine)
    return {
        "file": file,
        "profile": profile or "built-in example (illustrative values, not a real machine)",
        "complete": time.complete and report.complete,
        "time": {
            "summary": time_summary(program, time),
            "complete": time.complete,
            "timed_s": round(time.timed_s, 1),
            "cutting_s": round(time.cutting_s, 1),
            "rapid_s": round(time.rapid_s, 1),
            "dwell_s": round(time.dwell_s, 1),
            "tool_change_s": round(time.tool_change_s, 1),
            "timed_s_per_tool": {
                "before first M6" if tool is None else f"T{tool}": round(seconds, 1)
                for tool, seconds in time.per_tool.items()
            },
            "untimed": grouped([({"reason": u.reason}, u.line) for u in time.untimed]),
        },
        "risks": {
            "summary": risk_summary(program, report),
            "total": len(report.risks),
            "by_code": dict(Counter(r.code for r in report.risks)),
            "unchecked_expected": grouped(
                [({"check": u.check}, u.line) for u in report.unchecked if u.expected]
            ),
            "unchecked_other": grouped(
                [
                    ({"check": u.check, "reason": u.reason}, u.line)
                    for u in report.unchecked
                    if not u.expected
                ]
            ),
        },
        "issues": grouped(
            [
                (
                    {"severity": i.severity, "code": i.code, "message": i.message[:MAX_MESSAGE]},
                    i.line,
                )
                for i in program.issues
            ]
        ),
    }


@mcp.tool()
def list_risks(
    file: str, profile: str | None = None, offset: Offset = 0, limit: Limit = 20
) -> dict[str, Any]:
    """Risk findings by line (paged) and the checks that could not be done (grouped)."""
    machine = get_machine(profile)
    program = load_program(file)
    report = check_risks(program, machine)
    risks = [
        {"line": r.line, "severity": r.severity, "code": r.code, "message": r.message}
        | ({"block_delete": r.block_delete} if r.block_delete else {})
        for r in report.risks
    ]
    return {
        "summary": risk_summary(program, report),
        "complete": report.complete,
        "risks": page(risks, offset, limit),
        "unchecked": grouped(
            [
                ({"check": u.check, "reason": u.reason, "expected": u.expected}, u.line)
                for u in report.unchecked
            ]
        ),
    }


@mcp.tool()
def list_tool_changes(
    file: str, profile: str | None = None, offset: Offset = 0, limit: Limit = 20
) -> dict[str, Any]:
    """Tool changes (M6) in program order, with the total tool change time."""
    machine = get_machine(profile)
    program = load_program(file)
    changes = [
        {"line": e.line, "tool": e.tool, "previous": e.previous}
        for e in program.events
        if isinstance(e, ToolChange)
    ]
    complete = only_issues(program, KEEPS_TOOL_CHANGES)
    summary = f"{len(changes)} tool changes"
    if not complete:
        summary = (
            f"at least {summary}: parts of the program were not interpreted, "
            "see analyze_program issues"
        )
    if program.block_skipped:
        summary += "; listed with the / (block delete) lines run"
    return {
        "summary": summary,
        "complete": complete,
        "tool_change_s": round(len(changes) * machine.tool_change_s, 1),
        "changes": page(changes, offset, limit),
    }


if __name__ == "__main__":
    mcp.run("stdio")
