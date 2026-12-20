"""Modal interpreter: G-code text -> moves, events and issues (see model.py)."""

from geometry import arc_from_centre, arc_from_radius
from model import (
    Dwell,
    Issue,
    LengthComp,
    Move,
    Point,
    Program,
    ProgramEnd,
    ProgramStop,
    SpindleChange,
    ToolChange,
)
from tokenizer import Word, split_words, strip_comments

MOTION = {"G0": "rapid", "G1": "linear", "G2": "arc_cw", "G3": "arc_ccw"}
CYCLES = {f"G{n}" for n in (73, 74, 76, *range(81, 90))}
WORK_OFFSETS = {f"G{n}" for n in range(54, 60)}
# At most one code of each group per block.
GROUPS = {
    "motion": {*MOTION, *CYCLES, "G80"},
    "plane": {"G17", "G18", "G19"},
    "units": {"G20", "G21"},
    "distance": {"G90", "G91"},
    "feed_mode": {"G93", "G94", "G95"},
    "comp": {"G40", "G41", "G42"},
    "length": {"G43", "G49"},
    "work_offset": WORK_OFFSETS,
    "spindle": {"M3", "M4", "M5"},
    "end": {"M2", "M30"},
}
SUPPORTED = {
    *MOTION, "G4", "G17", "G20", "G21", "G40", "G43", "G49", "G80", "G90", "G91", "G91.1", "G94",
    *WORK_OFFSETS, "M0", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M30",
}
# Unsupported codes that do not change what the axis words of their block mean.
KEEPS_MOTION = {"G18", "G19", "G41", "G42", "G61", "G64", "G93", "G95", "G98", "G99"}


class Interpreter:
    def __init__(self, skip_block_delete: bool = False):
        self.skip_block_delete = skip_block_delete
        self.program = Program()
        self.line = 0
        self.ended = False
        self.position = Point()
        self.lost = False  # position was dropped, not only never set or changed by M6
        self.motion = None  # G0..G3, a canned cycle, or None
        self.plane = "G17"
        self.inch = False
        self.absolute = True
        self.feed_mode = "G94"
        self.feed = None
        self.speed = None
        self.spindle = "off"
        self.coolant = False
        self.tool = None
        self.next_tool = None
        self.length_comp = False
        self.h = None
        self.work_offset = "G54"
        self.seen = set()  # modal groups set by the program, plus one-time notices

    def issue(self, severity: str, code: str, message: str, incomplete: bool = False):
        self.program.issues.append(Issue(self.line, severity, code, message, incomplete))

    def error(self, code: str, message: str):
        self.issue("error", code, message, incomplete=True)

    def once(self, key: str, severity: str, message: str):
        if key not in self.seen:
            self.seen.add(key)
            self.issue(severity, key, message)

    def run(self, text: str) -> Program:
        lines = text.lstrip("\ufeff").splitlines()
        for self.line, raw in enumerate(lines, start=1):
            self.run_line(raw.strip())
            if self.ended:
                self.check_after_end(lines[self.line:])
                break
        if not self.program.moves:
            self.issue("warning", "no_moves", "no moves found", True)
        if not self.ended:
            self.issue("warning", "no_program_end", "no M2 or M30 found", True)
        return self.program

    def check_after_end(self, rest: list[str]):
        for number, raw in enumerate(rest, start=self.line + 1):
            try:
                code = strip_comments(raw)
            except ValueError:
                code = raw
            if code not in ("", "%"):
                self.line = number
                self.issue("warning", "code_after_end", "code after program end is ignored", True)
                return

    def run_line(self, raw: str):
        if raw == "%":
            return
        if raw.startswith("/"):
            if self.skip_block_delete:
                return
            raw = raw[1:]
        try:
            code = strip_comments(raw)
            if "#" in code or "[" in code or "]" in code:
                self.error("macro", "macro variables and expressions are not supported")
                self.forget({})
                return
            words = split_words(code)
        except ValueError as exc:
            self.error("syntax", str(exc))
            self.forget({})  # the lost block may have moved any axis
            return
        if words and words[0].letter == "O":
            words = words[1:]
        self.run_block([word for word in words if word.letter != "N"])

    def run_block(self, words: list[Word]):
        codes = [word.code for word in words if word.letter in "GM"]
        args = {}
        for word in words:
            if word.letter in "GM":
                continue
            if word.letter in args:
                return self.reject(f"{word.letter} appears twice in one block")
            args[word.letter] = word
        for group, members in GROUPS.items():
            if len(members.intersection(codes)) > 1 or any(
                codes.count(member) > 1 for member in members
            ):
                return self.reject(f"conflicting {group} codes in one block")

        blocks_motion = False
        for code in codes:
            if code not in SUPPORTED:
                self.error("unsupported_code", f"{code} is not supported")
                blocks_motion |= code.startswith("G") and code not in KEEPS_MOTION

        self.apply_modes(codes, args)
        self.apply_machine(codes, args)

        explicit_motion = next((c for c in codes if c in GROUPS["motion"]), None)
        if explicit_motion:
            self.motion = None if explicit_motion == "G80" else explicit_motion
        if "G4" in codes:
            self.dwell(args, explicit_motion)

        axes = {letter: args.pop(letter) for letter in "XYZ" if letter in args}
        offsets = {letter: args.pop(letter) for letter in "IJR" if letter in args}
        if self.motion in CYCLES:
            if axes or explicit_motion:
                if not explicit_motion:
                    self.error("unsupported_code", f"hole position of canned cycle {self.motion}")
                self.forget({})
            offsets = {}
            for letter in "PQKL":
                args.pop(letter, None)
        elif blocks_motion:
            if axes or not set(codes).isdisjoint({"G28", "G30"}):
                self.forget(axes)
            offsets = {}
        elif self.motion in ("G2", "G3") and (axes or offsets):
            self.move(axes, offsets)
            offsets = {}  # consumed by the arc
        elif axes:
            if self.motion:
                self.move(axes, {})
            else:
                self.error("no_motion_mode", "axis words without an active G0-G3")
                self.forget(axes)

        for letter in [*args, *offsets]:
            kind = "rotary axis" if letter in "ABC" else "word"
            self.error("unsupported_word", f"{kind} {letter} is not supported or not used here")

        end = next((c for c in codes if c in GROUPS["end"]), None)
        if end:
            self.program.events.append(ProgramEnd(self.line, end))
            self.ended = True

    def reject(self, message: str):
        self.error("syntax", message)
        self.forget({})

    def forget(self, axes: dict):
        """Mark the given axes unknown, or all of them if none is given."""
        lost = {letter.lower(): None for letter in (axes or "XYZ")}
        self.position = self.position._replace(**lost)
        self.lost = True

    def apply_modes(self, codes: list[str], args: dict):
        """Units, plane, distance, feed, offsets and compensation."""
        for code in codes:
            if code in ("G20", "G21"):
                self.seen.add("units")
                if self.inch != (code == "G20"):
                    self.inch = code == "G20"
                    self.feed = None  # the old F value was in the other unit
            elif code in ("G90", "G91"):
                self.seen.add("distance")
                self.absolute = code == "G90"
            elif code in ("G17", "G18", "G19"):
                self.plane = code
            elif code in ("G93", "G94", "G95"):
                if code != self.feed_mode:
                    self.feed = None
                self.feed_mode = code
            elif code in WORK_OFFSETS:
                if "work_offset" in self.seen or self.program.moves:
                    if code != self.work_offset:
                        self.forget({})  # coordinates refer to another origin
                self.seen.add("work_offset")
                self.work_offset = code
                self.once(f"offset_{code}", "info", f"{code} noted, offset values are not applied")
            elif code in ("G43", "G49"):
                self.length_comp = code == "G43"
                h = args.pop("H", None)
                self.h = self.integer(h) if h and code == "G43" else None
                self.program.events.append(LengthComp(self.line, self.length_comp, self.h))

        if "F" in args:
            value = args.pop("F").value
            if value < 0:
                self.error("bad_value", "F must not be negative")
            elif self.feed_mode == "G94":
                self.feed = self.mm(value)

    def apply_machine(self, codes: list[str], args: dict):
        """Spindle speed, tool change, spindle and coolant."""
        speed = args.pop("S", None)
        if speed:
            if speed.value < 0:
                self.error("bad_value", "S must not be negative")
                speed = None
            else:
                self.speed = speed.value
        if "T" in args:
            self.next_tool = self.integer(args.pop("T"))
        if "M6" in codes:
            self.tool_change()

        state = {"M3": "cw", "M4": "ccw", "M5": "off"}
        command = next((c for c in codes if c in state), None)
        if command:
            self.spindle = state[command]
        if command or speed:
            self.program.events.append(SpindleChange(self.line, self.spindle, self.speed))

        if "M7" in codes or "M8" in codes:
            self.coolant = True
        if "M9" in codes:
            self.coolant = False
        for code in codes:
            if code in ("M0", "M1"):
                self.program.events.append(ProgramStop(self.line, code))

    def tool_change(self):
        if self.next_tool is None:
            self.error("no_tool", "M6 without a T number")
            return
        self.program.events.append(ToolChange(self.line, self.next_tool, self.tool))
        self.tool = self.next_tool
        self.spindle = "off"  # M6 stops the spindle
        self.position = self.position._replace(z=None)  # the change position is machine specific

    def dwell(self, args: dict, explicit_motion: str | None):
        p = args.pop("P", None)
        x = None if explicit_motion else args.pop("X", None)
        if (p is None) == (x is None):
            return self.error("bad_dwell", "G4 needs exactly one of P or X")
        word = p or x
        if word.value < 0:
            return self.error("bad_dwell", "dwell time must not be negative")
        seconds = word.value / 1000 if p and not p.decimal else word.value
        self.program.events.append(Dwell(self.line, seconds))
        self.issue(
            "warning",
            "dwell_dialect",
            f"G4 read as {seconds:g} s; P units depend on the control (Fanuc style assumed)",
        )

    def move(self, axes: dict, offsets: dict):
        if "units" not in self.seen:
            self.once("units_assumed", "warning", "no G20/G21 before motion, mm assumed")
        if "distance" not in self.seen:
            self.once("distance_assumed", "warning", "no G90/G91 before motion, G90 assumed")

        start = self.position
        end = start
        for letter, word in axes.items():
            name, value = letter.lower(), self.mm(word.value)
            if not self.absolute:
                old = getattr(start, name)
                if old is None:
                    self.error("unknown_position", f"incremental {letter} from an unknown position")
                    value = None
                    self.lost = True
                else:
                    value += old
            end = end._replace(**{name: value})
        self.position = end
        position_lost = self.lost and None in (*start, *end)
        if None not in end:
            self.lost = False

        kind = MOTION[self.motion]
        feed = None if kind == "rapid" else self.feed
        if kind != "rapid" and not feed:
            self.error("no_feed", "cutting move without a known feed rate")
        arc = self.arc(start, end, offsets) if kind.startswith("arc") else None
        self.program.moves.append(
            Move(
                self.line, kind, start, end, feed, self.spindle, self.speed, self.coolant,
                self.tool, self.length_comp, self.h, self.work_offset, arc,
                "".join(axes), position_lost,
            )
        )

    def arc(self, start: Point, end: Point, offsets: dict):
        if self.plane != "G17":
            return self.error("unsupported_plane", f"arc in {self.plane} is not computed")
        if None in (*start[:2], *end[:2]):
            return self.error("unknown_position", "arc needs a known X and Y start and end")
        cw = self.motion == "G2"
        values = {letter: self.mm(word.value) for letter, word in offsets.items()}
        try:
            if "R" in values:
                if len(values) > 1:
                    raise ValueError("use either R or I/J, not both")
                return arc_from_radius(start[:2], end[:2], values["R"], cw, self.inch)
            if not values:
                raise ValueError("arc without I, J or R")
            centre = (start.x + values.get("I", 0.0), start.y + values.get("J", 0.0))
            return arc_from_centre(start[:2], end[:2], centre, cw, self.inch)
        except ValueError as exc:
            self.error("bad_arc", str(exc))

    def mm(self, value: float) -> float:
        return value * 25.4 if self.inch else value

    def integer(self, word: Word) -> int | None:
        if word.value < 0 or word.value != int(word.value):
            self.error("bad_value", f"{word.letter} must be a non-negative integer")
            return None
        return int(word.value)


def interpret(text: str, skip_block_delete: bool = False) -> Program:
    program = Interpreter(skip_block_delete).run(text)
    has_block_delete = any(line.lstrip().startswith("/") for line in text.splitlines())
    if has_block_delete and not skip_block_delete:
        program.block_skipped = Interpreter(skip_block_delete=True).run(text)
    return program
