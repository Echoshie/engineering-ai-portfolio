"""Output data model of the interpreter. All lengths are in mm, feeds in mm/min."""

from dataclasses import dataclass, field
from typing import NamedTuple


class Point(NamedTuple):
    """Position in the active work offset. None means the axis position is unknown."""

    x: float | None = None
    y: float | None = None
    z: float | None = None


@dataclass(frozen=True)
class Arc:
    """XY arc geometry. The direction is given by the move type."""

    centre: tuple[float, float]
    radius: float
    sweep_deg: float  # 0 < sweep <= 360


@dataclass(frozen=True)
class Move:
    line: int
    type: str  # "rapid", "linear", "arc_cw", "arc_ccw"
    start: Point
    end: Point
    feed: float | None  # None for rapids and when the feed is unknown
    spindle: str  # "off", "cw", "ccw"
    speed: float | None  # programmed S in rpm, also kept while the spindle is off
    coolant: bool
    tool: int | None  # None until the first M6
    length_comp: bool  # True after G43, False after G49
    h: int | None
    work_offset: str  # "G54".."G59", offsets are not applied
    arc: Arc | None = None  # None for lines and for arcs that could not be computed
    axes: str = ""  # axis words of the block, e.g. "XZ"
    position_lost: bool = False  # an unknown axis is not just the program start or M6


@dataclass(frozen=True)
class ToolChange:
    line: int
    tool: int
    previous: int | None


@dataclass(frozen=True)
class Dwell:
    line: int
    seconds: float


@dataclass(frozen=True)
class SpindleChange:
    line: int
    state: str
    speed: float | None


@dataclass(frozen=True)
class ProgramEnd:
    line: int
    code: str  # "M2" or "M30"


@dataclass(frozen=True)
class LengthComp:
    line: int
    active: bool  # True for G43, False for G49
    h: int | None


@dataclass(frozen=True)
class ProgramStop:
    line: int
    code: str  # "M0" or "M1", the machine waits for the operator


Event = ToolChange | Dwell | SpindleChange | LengthComp | ProgramStop | ProgramEnd


@dataclass(frozen=True)
class Issue:
    line: int
    severity: str  # "info", "warning", "error"
    code: str
    message: str
    incomplete: bool  # True if the moves/events no longer describe the whole program


@dataclass
class Program:
    moves: list[Move] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    # Same program with the "/" lines skipped, set only if it has such lines.
    block_skipped: "Program | None" = None

    @property
    def incomplete(self) -> bool:
        return any(issue.incomplete for issue in self.issues)
