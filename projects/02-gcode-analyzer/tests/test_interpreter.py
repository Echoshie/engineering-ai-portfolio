"""Small hand-written programs with hand-checked expected values."""

import pytest

from interpreter import interpret
from model import Dwell, LengthComp, Point, ProgramEnd, ProgramStop, SpindleChange, ToolChange

# Known start at (0, 0, 0), metric, absolute, feed set.
HEAD = "G21 G90 G17\nG0 X0 Y0 Z0\nF100\n"


def codes(program):
    return [issue.code for issue in program.issues]


def run(body):
    return interpret(HEAD + body + "\nM30")


def test_clean_program():
    program = interpret(
        "%\nO0001 (PART)\nN10 G21 G90 G17 G54\nN20 T2 M6\nN30 S3000 M3 M8\n"
        "N40 G0 X10 Y5\nN50 G43 H2 Z2\nN60 G1 Z-1 F200\nN70 M5 M9\nN80 M30\n%\n"
    )
    assert not program.incomplete
    assert codes(program) == ["offset_G54"]
    rapid, down, plunge = program.moves
    assert rapid.start == Point() and rapid.end == Point(10, 5, None)
    assert down.end == Point(10, 5, 2) and down.length_comp and down.h == 2
    assert (plunge.line, plunge.type, plunge.feed) == (8, "linear", 200)
    assert (plunge.spindle, plunge.speed, plunge.coolant, plunge.tool) == ("cw", 3000, True, 2)
    assert program.events == [
        ToolChange(4, 2, None),
        SpindleChange(5, "cw", 3000),
        LengthComp(7, True, 2),
        SpindleChange(9, "off", 3000),
        ProgramEnd(10, "M30"),
    ]


@pytest.mark.parametrize("word, kind", [("G2", "arc_cw"), ("G3", "arc_ccw")])
def test_full_circle(word, kind):
    program = run(f"{word} I10 J0")
    move = program.moves[-1]
    assert move.type == kind and move.end == move.start == Point(0, 0, 0)
    assert move.arc.centre == (10, 0)
    assert (move.arc.radius, move.arc.sweep_deg) == (10, 360)
    assert not program.incomplete


# From (0,0) to (10,10) with |R| = 10 the centre is (10,0) or (0,10).
@pytest.mark.parametrize(
    "block, centre, sweep",
    [
        ("G2 X10 Y10 R10", (10, 0), 90),
        ("G2 X10 Y10 R-10", (0, 10), 270),
        ("G3 X10 Y10 R10", (0, 10), 90),
        ("G3 X10 Y10 R-10", (10, 0), 270),
    ],
)
def test_r_arcs(block, centre, sweep):
    arc = run(block).moves[-1].arc
    assert arc.centre == pytest.approx(centre)
    assert arc.sweep_deg == pytest.approx(sweep)


def test_semicircle_and_helix():
    move = run("G3 X20 Y0 Z-2 I10").moves[-1]
    assert move.end == Point(20, 0, -2)
    assert move.arc.sweep_deg == pytest.approx(180)
    assert run("G2 X20 R10").moves[-1].arc.centre == pytest.approx((10, 0))


@pytest.mark.parametrize(
    "block",
    [
        "G2 X20 Y0 I10.6",  # radius 10.6 at the start, 9.4 at the end
        "G2 X20 Y0 R9",  # radius shorter than half the chord
        "G2 X0 Y0 R10",  # R with end == start
        "G2 X10 Y10",  # no I, J or R
        "G2 X10 Y10 I10 R10",
    ],
)
def test_bad_arcs(block):
    program = run(block)
    assert codes(program) == ["bad_arc"] and program.incomplete
    assert program.moves[-1].arc is None and program.issues[0].line == 4


# End radius error is twice the I error: I = 10 + e gives radii 10 + e and 10 - e.
@pytest.mark.parametrize("i, ok", [("10.004", True), ("10.006", False)])
def test_radius_tolerance_mm(i, ok):
    assert (run(f"G2 X20 I{i}").moves[-1].arc is not None) == ok


@pytest.mark.parametrize("i, ok", [("1.0002", True), ("1.001", False)])
def test_radius_tolerance_inch(i, ok):
    program = interpret(f"G20 G90\nG0 X0 Y0\nF10\nG2 X2 I{i}\nM2")
    assert (program.moves[-1].arc is not None) == ok


def test_g91():
    program = run("G91 G1 X10 Y5\nX10 Z-1\nG90 X1")
    assert [m.end for m in program.moves[1:]] == [(10, 5, 0), (20, 5, -1), (1, 5, -1)]


def test_incremental_from_unknown_position():
    program = interpret("G21 G91\nG0 X5\nM30")
    assert program.moves[0].end == Point() and codes(program) == ["unknown_position"]


def test_g20_converts_to_mm():
    program = interpret("G20 G90\nG0 X0 Y0 Z0\nG1 X1 F10\nG3 X1 Y0 I-1\nM2")
    line, circle = program.moves[1:]
    assert line.end.x == pytest.approx(25.4) and line.feed == pytest.approx(254)
    assert circle.arc.radius == pytest.approx(25.4) and circle.arc.centre == pytest.approx((0, 0))


@pytest.mark.parametrize(
    "block, seconds",
    [("G4 P10", 0.01), ("G4 P10.", 10), ("G4 P1.5", 1.5), ("G4 X2", 2)],
)
def test_dwell(block, seconds):
    program = run(block)
    assert Dwell(4, seconds) in program.events
    assert codes(program) == ["dwell_dialect"] and not program.incomplete
    assert len(program.moves) == 1  # X belongs to the dwell, it is not a move


def test_comments_spacing_and_case():
    program = run("g1x10y-.5 (side ; face) ; rest G0 X99\n(G0 X99)\n G 1 X 20 ")
    assert [m.end for m in program.moves[1:]] == [(10, -0.5, 0), (20, -0.5, 0)]
    assert not program.issues


def test_block_delete():
    text = HEAD + "/G1 X10\nM30"
    assert interpret(text).moves[-1].end.x == 10
    assert len(interpret(text, skip_block_delete=True).moves) == 1


def test_modal_motion_and_feed():
    program = run("G1 X1\nX2\nF300\nY3\nG0 Z5\nG1 Z0")
    assert [(m.type, m.feed) for m in program.moves[1:]] == [
        ("linear", 100), ("linear", 100), ("linear", 300), ("rapid", None), ("linear", 300),
    ]


def test_missing_feed():
    program = interpret("G21 G90\nG1 X1\nM30")
    assert codes(program) == ["no_feed"] and program.moves[0].feed is None


@pytest.mark.parametrize(
    "block",
    [
        "G81 X1 Y1 Z-5 R2 F100", "G41 D1", "G28 G91 Z0", "G53 G0 Z0", "G92 X0", "G93", "G95",
        "#1=5", "G1 X[1+2]", "G0 A90", "E5", "M98 P100", "G18", "G54.1 P1",
    ],
)
def test_unsupported(block):
    program = run(block)
    assert program.incomplete
    assert all(issue.line == 4 for issue in program.issues)


@pytest.mark.parametrize("block", ["G1 X", "X1.2.3", "X1 0", "(open", "stray)", "G1 X1 X2", "G0 G1 X1"])
def test_malformed(block):
    program = run(block)
    assert codes(program) == ["syntax"] and program.issues[0].line == 4
    assert len(program.moves) == 1


def test_position_unknown_after_home():
    program = run("G28 G91 Z0\nG90 G0 X5")
    assert program.moves[-1].start == Point(0, 0, None)


def test_offset_block_is_not_a_move():
    program = run("G92 X100\nG0 Y1")
    assert len(program.moves) == 2 and program.moves[-1].start == Point(None, 0, 0)


def test_canned_cycle_is_modal():
    program = run("G81 X1 Y1 Z-5 R2\nX2\nG80\nG0 X3")
    assert [issue.line for issue in program.issues] == [4, 5]
    assert len(program.moves) == 2 and program.moves[-1].start == Point()


def test_program_end():
    program = interpret("G21 G90\nM30\n(note)\n%\n(a) G0 X1")
    assert not program.moves and codes(program) == ["code_after_end", "no_moves"]
    assert codes(interpret("G21")) == ["no_moves", "no_program_end"]
    assert program.issues[0].line == 5


def test_offsets_outside_an_arc_are_reported():
    assert codes(run("G1 X1 I5")) == ["unsupported_word"]


def test_program_stops_and_mist_coolant_are_supported():
    program = run("M7\nG1 X1\nM0\nM1")
    assert not program.issues and program.moves[-1].coolant
    assert program.events[:2] == [ProgramStop(6, "M0"), ProgramStop(7, "M1")]
