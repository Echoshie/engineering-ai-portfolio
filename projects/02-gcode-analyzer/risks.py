"""Risk rules on the interpreted program. All coordinates are work coordinates.

The stock box is not updated as material is removed, and the tool is a point: its
diameter is ignored.
"""

from dataclasses import dataclass

from geometry import SAME_POINT, arc_points, clip_segment, travel
from machine import Machine
from model import LengthComp, Move, Program, SpindleChange, ToolChange

AXES = "XYZ"


@dataclass(frozen=True)
class Risk:
    line: int
    severity: str  # "warning" or "error"
    code: str
    message: str


@dataclass(frozen=True)
class Unchecked:
    line: int
    check: str  # the risk code that could not be evaluated
    reason: str


@dataclass(frozen=True)
class RiskReport:
    risks: list[Risk]
    unchecked: list[Unchecked]
    complete: bool  # False: no risk found does not mean the program was fully checked


class Checker:
    def __init__(self, program: Program, machine: Machine):
        self.program = program
        self.machine = machine
        self.risks: list[Risk] = []
        self.unchecked: list[Unchecked] = []
        self.unknown_lines = {i.line for i in program.issues if i.code == "unknown_position"}
        self.changes = [e for e in program.events if isinstance(e, ToolChange)]
        self.g43_lines = [e.line for e in program.events if isinstance(e, LengthComp) and e.active]

    def risk(self, line: int, severity: str, code: str, message: str):
        self.risks.append(Risk(line, severity, code, message))

    def skip(self, line: int, check: str, reason: str):
        self.unchecked.append(Unchecked(line, check, reason))

    def tool_change_before(self, line: int) -> ToolChange | None:
        return next((c for c in reversed(self.changes) if c.line <= line), None)

    def run(self) -> RiskReport:
        active = set()  # state problems of the previous cutting move
        for move in self.program.moves:
            if move.type == "rapid":
                if not self.rapid_into_stock(move):
                    self.rapid_below_clearance(move)
            else:
                active = self.cutting_state(move, active)
            self.travel_limits(move)
        self.spindle_limit()
        self.h_mismatch()
        for issue in self.program.issues:
            if issue.code == "no_program_end":
                self.risk(issue.line, "warning", "no_program_end", "no M2 or M30")
        self.risks.sort(key=lambda r: r.line)
        complete = not self.unchecked and not self.program.incomplete
        return RiskReport(self.risks, self.unchecked, complete)

    def rapid_into_stock(self, move: Move) -> bool:
        dx, dy, dz = travel(move, self.unknown_lines)
        if dx == 0 and dy == 0 and dz is not None and dz >= 0:
            return False  # straight retract out of a cut
        stock = self.machine.stock
        for start, end, (low, high) in zip(move.start, move.end, stock):
            if start is not None and end is not None:
                if max(start, end) < low or min(start, end) > high:
                    return False  # this axis alone keeps the path clear
        if None in (*move.start, *move.end):
            self.skip(move.line, "rapid_into_stock", "position unknown")
            return False
        if clip_segment(move.start, move.end, stock) is None:
            return False
        self.risk(move.line, "error", "rapid_into_stock", "G0 path enters the stock box")
        return True

    def rapid_below_clearance(self, move: Move):
        dx, dy, _ = travel(move, self.unknown_lines)
        if dx == 0 and dy == 0:
            return
        limit = self.machine.stock[2][1] + self.machine.clearance_mm - SAME_POINT
        z0, z1 = move.start.z, move.end.z
        if z0 is not None and z1 is not None and min(z0, z1) >= limit:
            return
        inside = None  # part of the XY path over the stock
        xy_known = None not in (*move.start[:2], *move.end[:2])
        if xy_known:
            inside = clip_segment(move.start[:2], move.end[:2], self.machine.stock[:2])
            if inside is None:
                return  # never over the stock
        if not xy_known or z0 is None or z1 is None:
            self.skip(move.line, "rapid_below_clearance", "position unknown")
        elif min(z0 + t * (z1 - z0) for t in inside) < limit:
            self.risk(
                move.line, "warning", "rapid_below_clearance",
                "G0 XY move over stock below the clearance height",
            )

    def cutting_state(self, move: Move, active: set[str]) -> set[str]:
        """Spindle, feed and G43 rules, reported at the first move of each run."""
        found = {}
        if move.spindle == "off" or not move.speed:
            found["spindle_off"] = ("error", "cutting with spindle off or without speed")
        if not move.feed:
            found["no_feed"] = ("error", "cutting move without feed")
        elif move.feed > self.machine.max_feed_mm_min:
            found["feed_limit"] = ("warning", f"F{move.feed:g} mm/min is above the machine limit")
        change = self.tool_change_before(move.line)
        if change and not (
            move.length_comp and any(change.line <= line <= move.line for line in self.g43_lines)
        ):
            found["no_g43"] = ("error", f"cutting with T{change.tool} without G43 after M6")
        for code, (severity, message) in found.items():
            if code not in active:
                self.risk(move.line, severity, code, message)
        return set(found)

    def travel_limits(self, move: Move):
        if not self.machine.travel:
            return
        deltas = travel(move, self.unknown_lines)
        is_arc = move.type.startswith("arc")
        extent = [[value] for value in move.end]
        if is_arc and move.arc:
            for index, values in enumerate(zip(*arc_points(move))):
                extent[index] = list(values)
        elif is_arc:
            self.skip(move.line, "travel_limit", "arc extent unknown, only the end point checked")
        for index, axis in enumerate(AXES):
            limits = self.machine.travel.get(axis.lower())
            moved = deltas[index] != 0 or (is_arc and index < 2)
            if not limits or not moved:
                continue
            if move.end[index] is None:
                self.skip(move.line, "travel_limit", f"{axis} position unknown")
                continue
            low, high = min(extent[index]), max(extent[index])
            if low < limits[0] - SAME_POINT or high > limits[1] + SAME_POINT:
                worst = low if low < limits[0] - SAME_POINT else high
                self.risk(
                    move.line, "error", "travel_limit",
                    f"{axis}{worst:g} is outside {limits[0]:g}..{limits[1]:g}",
                )

    def spindle_limit(self):
        for event in self.program.events:
            if isinstance(event, SpindleChange) and event.state != "off" and event.speed:
                if event.speed > self.machine.max_spindle_rpm:
                    self.risk(
                        event.line, "warning", "spindle_limit",
                        f"S{event.speed:g} is above the machine limit",
                    )

    def h_mismatch(self):
        for event in self.program.events:
            if not isinstance(event, LengthComp) or event.h is None:
                continue
            change = self.tool_change_before(event.line)
            if change is None:
                self.skip(event.line, "h_mismatch", "tool in the spindle is unknown")
            elif event.h != change.tool:
                self.risk(
                    event.line, "warning", "h_mismatch", f"G43 H{event.h} with tool T{change.tool}"
                )


def check_risks(program: Program, machine: Machine) -> RiskReport:
    return Checker(program, machine).run()
