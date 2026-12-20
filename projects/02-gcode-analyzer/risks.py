"""Risk rules on the interpreted program. All coordinates are work coordinates.

The stock box is not updated as material is removed, and the tool is a point: its
diameter is ignored.
"""

from dataclasses import dataclass, replace

from geometry import SAME_POINT, arc_points, clip_segment, travel
from machine import Machine
from model import LengthComp, Move, Program, SpindleChange, ToolChange

AXES = "XYZ"
PROFILE_OFFSET = "G54"  # the stock box and travel limits are given in this work offset


@dataclass(frozen=True)
class Risk:
    line: int
    severity: str  # "warning" or "error"
    code: str
    message: str
    block_delete: str | None = None  # set if the finding depends on the "/" lines


@dataclass(frozen=True)
class Unchecked:
    line: int
    check: str  # the risk code that could not be evaluated
    reason: str
    expected: bool = False  # normal gap: position not yet known at the start or after M6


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
        self.comps = [e for e in program.events if isinstance(e, LengthComp)]
        self.active: dict[str, tuple] = {}  # state problems -> machine state when found

    def risk(self, line: int, severity: str, code: str, message: str):
        self.risks.append(Risk(line, severity, code, message))

    def skip(self, line: int, check: str, reason: str, expected: bool = False):
        self.unchecked.append(Unchecked(line, check, reason, expected))

    def skip_position(self, move: Move, check: str, reason: str = "position unknown"):
        self.skip(move.line, check, reason, expected=not move.position_lost)

    def tool_change_before(self, line: int) -> ToolChange | None:
        return next((c for c in reversed(self.changes) if c.line <= line), None)

    def run(self) -> RiskReport:
        for move in self.program.moves:
            if move.type != "rapid":
                self.cutting_state(move)
            elif "Z" in move.axes and self.tool_change_before(move.line):
                self.length_state(move)
            if move.work_offset != PROFILE_OFFSET:
                self.other_offset(move)
                continue
            if move.type == "rapid" and not self.rapid_into_stock(move):
                self.rapid_below_clearance(move)
            self.travel_limits(move)
        self.spindle_limit()
        self.length_offsets()
        for issue in self.program.issues:
            if issue.code == "no_program_end":
                self.risk(issue.line, "warning", "no_program_end", "no M2 or M30")
        self.risks.sort(key=lambda r: r.line)
        complete = not self.unchecked and not self.program.incomplete
        return RiskReport(self.risks, self.unchecked, complete)

    def other_offset(self, move: Move):
        checks = ["rapid_into_stock", "rapid_below_clearance"] if move.type == "rapid" else []
        if self.machine.travel:
            checks.append("travel_limit")
        for check in checks:
            reason = f"{move.work_offset} active, the profile applies to {PROFILE_OFFSET}"
            self.skip(move.line, check, reason)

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
            self.skip_position(move, "rapid_into_stock")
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
            self.skip_position(move, "rapid_below_clearance")
        elif min(z0 + t * (z1 - z0) for t in inside) < limit:
            self.risk(
                move.line, "warning", "rapid_below_clearance",
                "G0 XY move over stock below the clearance height",
            )

    def report_once(self, move: Move, code: str, state: tuple | None, severity="", message=""):
        """Report at the first move of a run. state is None if there is no problem.

        A tool change or a change of the related machine state starts a new run.
        """
        if state is None:
            self.active.pop(code, None)
            return
        state = (self.tool_change_before(move.line), *state)
        if self.active.get(code) != state:
            self.risk(move.line, severity, code, message)
            self.active[code] = state

    def cutting_state(self, move: Move):
        off = move.spindle == "off" or not move.speed
        self.report_once(
            move, "spindle_off", (move.spindle, move.speed) if off else None,
            "error", "cutting with spindle off or without speed",
        )
        self.report_once(
            move, "no_feed", (move.feed,) if not move.feed else None,
            "error", "cutting move without feed",
        )
        fast = bool(move.feed) and move.feed > self.machine.max_feed_mm_min
        self.report_once(
            move, "feed_limit", (move.feed,) if fast else None,
            "warning", f"F{move.feed or 0:g} mm/min is above the machine limit",
        )
        self.length_state(move)

    def length_state(self, move: Move):
        """Tool length compensation: G43 with a non-zero H, issued after the last M6."""
        change = self.tool_change_before(move.line)
        comp = next((c for c in reversed(self.comps) if c.line <= move.line), None)
        fresh = comp and (not change or comp.line >= change.line)
        if fresh and move.length_comp and move.h:
            self.report_once(move, "no_g43", None)
        elif change or comp:
            message = (
                f"Z move or cut with T{change.tool} without G43 H after M6"
                if change
                else "cutting without tool length compensation (G49, or G43 without H)"
            )
            state = (comp, move.length_comp, move.h)
            self.report_once(move, "no_g43", state, "error", message)
        elif "no_g43" not in self.active:
            self.skip(move.line, "no_g43", "no M6 or G43 in the program before this cut")
            self.active["no_g43"] = ()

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
                self.skip_position(move, "travel_limit", f"{axis} position unknown")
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

    def length_offsets(self):
        for event in self.comps:
            if not event.active:
                continue
            if not event.h:
                self.risk(
                    event.line, "error", "g43_no_h", "G43 without H, or H0, gives no compensation"
                )
                continue
            change = self.tool_change_before(event.line)
            if change is None:
                self.skip(event.line, "h_mismatch", "tool in the spindle is unknown")
            elif event.h != change.tool:
                self.risk(
                    event.line, "warning", "h_mismatch", f"G43 H{event.h} with tool T{change.tool}"
                )


def merge_block_delete(run: RiskReport, skipped: RiskReport) -> RiskReport:
    """Union of both ways, marking the findings that only one of them has."""
    risks = [
        r if r in skipped.risks else replace(r, block_delete="only with / lines run")
        for r in run.risks
    ]
    risks += [
        replace(r, block_delete="only with / lines skipped")
        for r in skipped.risks
        if r not in run.risks
    ]
    unchecked = {}
    for u in [*run.unchecked, *skipped.unchecked]:
        key = (u.line, u.check, u.reason)
        if key not in unchecked or not u.expected:
            unchecked[key] = u
    return RiskReport(
        sorted(risks, key=lambda r: r.line),
        sorted(unchecked.values(), key=lambda u: u.line),
        run.complete and skipped.complete,
    )


def check_risks(program: Program, machine: Machine) -> RiskReport:
    report = Checker(program, machine).run()
    if program.block_skipped is None:
        return report
    return merge_block_delete(report, Checker(program.block_skipped, machine).run())
