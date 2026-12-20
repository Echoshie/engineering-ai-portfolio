"""Machining time from path length and feed. No acceleration model: real cycles take longer.

Rapids assume all axes move at once, each at the rapid rate, so the longest axis travel
sets the time. Cutting feeds above the machine limit are timed at the limit.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from geometry import travel
from machine import Machine
from model import Dwell, Move, Program, ProgramStop, ToolChange


@dataclass(frozen=True)
class Untimed:
    line: int
    reason: str


@dataclass(frozen=True)
class TimeEstimate:
    cutting_s: float
    rapid_s: float
    dwell_s: float
    tool_change_s: float
    per_tool: dict[int | None, float]  # None: before the first M6
    untimed: list[Untimed]  # moves that are missing from the times
    program_stops: int  # M0/M1, operator time is not included
    complete: bool  # False: timed_s is not the time of the whole program

    @property
    def timed_s(self) -> float:
        return self.cutting_s + self.rapid_s + self.dwell_s + self.tool_change_s


def move_seconds(move: Move, machine: Machine, unknown_lines: set[int]) -> float | str:
    """Duration of one move, or the reason why it cannot be timed."""
    deltas = travel(move, unknown_lines)
    if None in deltas:
        return "unknown start or end position"
    if move.type == "rapid":
        return max(map(abs, deltas)) / machine.rapid_mm_min * 60
    if not move.feed:
        return "unknown or zero feed"
    if move.type == "linear":
        length = math.hypot(*deltas)
    elif move.arc:
        length = math.hypot(move.arc.radius * math.radians(move.arc.sweep_deg), deltas[2])
    else:
        return "arc could not be computed"
    return length / min(move.feed, machine.max_feed_mm_min) * 60


def estimate_time(program: Program, machine: Machine) -> TimeEstimate:
    unknown_lines = {i.line for i in program.issues if i.code == "unknown_position"}
    totals = {"rapid": 0.0, "cutting": 0.0, "dwell": 0.0, "change": 0.0}
    per_tool = defaultdict(float)
    untimed = []

    def add(kind: str, tool: int | None, seconds: float):
        totals[kind] += seconds
        per_tool[tool] += seconds

    for move in program.moves:
        result = move_seconds(move, machine, unknown_lines)
        if isinstance(result, str):
            untimed.append(Untimed(move.line, result))
        else:
            add("rapid" if move.type == "rapid" else "cutting", move.tool, result)

    changes = [e for e in program.events if isinstance(e, ToolChange)]
    for change in changes:
        add("change", change.tool, machine.tool_change_s)
    for dwell in (e for e in program.events if isinstance(e, Dwell)):
        tool = next((c.tool for c in reversed(changes) if c.line <= dwell.line), None)
        add("dwell", tool, dwell.seconds)

    return TimeEstimate(
        cutting_s=totals["cutting"],
        rapid_s=totals["rapid"],
        dwell_s=totals["dwell"],
        tool_change_s=totals["change"],
        per_tool=dict(per_tool),
        untimed=untimed,
        program_stops=sum(isinstance(e, ProgramStop) for e in program.events),
        complete=not untimed and not program.incomplete,
    )
