"""Stock X0..100 Y0..80 Z-20..0, clearance 5, max feed 1000, max spindle 8000."""

import pytest

from interpreter import interpret
from machine import parse_machine
from risks import check_risks
from test_machine import GOOD

MACHINE = parse_machine(GOOD | {"travel_mm": {"x": [-50, 150], "y": [-50, 130], "z": [-30, 100]}})
# Tool, spindle, start at (-20, -20, 50), outside the stock footprint.
HEAD = "G21 G90 G17\nT1 M6\nS1000 M3\nG0 G43 H1 Z50\nG0 X-20 Y-20\nF500\n"
FIRST = 7  # line number of the first body line


def report(body, end="\nM30"):
    return check_risks(interpret(HEAD + body + end), MACHINE)


def found(body, code, end="\nM30"):
    return [r.line for r in report(body, end).risks if r.code == code]


def test_clean_program_has_no_risks():
    result = report("G0 X10 Y10\nG0 Z5\nG1 Z-2\nG1 X50\nG0 Z50\nG0 X-20")
    assert result.risks == []
    # Only the first Z move, made from an unknown height, cannot be checked.
    assert {u.line for u in result.unchecked} == {4} and not result.complete


@pytest.mark.parametrize(
    "body",
    [
        "G0 X10 Y10\nG0 Z-1",  # plunge into the stock
        "G0 Z-5\nG0 X120 Y90",  # passes through, both ends outside
    ],
)
def test_rapid_into_stock(body):
    assert found(body, "rapid_into_stock") == [FIRST + 1]


@pytest.mark.parametrize(
    "body",
    [
        "G0 X10 Y10\nG0 Z1",  # stops above the stock
        "G0 Z-5\nG0 X120 Y-20",  # passes beside the stock
        "G0 X10 Y10\nG1 Z-2\nG0 Z50",  # straight retract
    ],
)
def test_no_rapid_into_stock(body):
    assert found(body, "rapid_into_stock") == []


def test_rapid_below_clearance():
    assert found("G0 Z3\nG0 X10 Y10", "rapid_below_clearance") == [FIRST + 1]


@pytest.mark.parametrize(
    "body",
    [
        "G0 Z5\nG0 X10 Y10",  # exactly at clearance height
        "G0 Z3\nG0 X120",  # low, but not over the stock
    ],
)
def test_no_rapid_below_clearance(body):
    assert found(body, "rapid_below_clearance") == []


def test_unknown_position_is_unchecked_not_a_risk():
    result = check_risks(interpret("G21 G90\nG0 Z-5\nG0 X10\nM30"), MACHINE)
    assert result.risks == [] and not result.complete
    assert {(u.line, u.check) for u in result.unchecked} == {
        (2, "rapid_into_stock"), (3, "rapid_into_stock"), (3, "rapid_below_clearance"),
    }


@pytest.mark.parametrize("off", ["M5", "S0"])
def test_spindle_off(off):
    # Reported once per run of affected moves.
    assert found(f"{off}\nG1 X-10\nG1 X-5", "spindle_off") == [FIRST + 1]


def test_spindle_on():
    assert found("G1 X-10", "spindle_off") == []


def test_no_feed():
    assert found("F0\nG1 X-10", "no_feed") == [FIRST + 1]
    assert found("G1 X-10", "no_feed") == []


def test_no_g43_after_tool_change():
    # The old G43 stays active on the machine, so it does not count for T2.
    assert found("T2 M6\nS1000 M3\nG1 X-10", "no_g43") == [FIRST + 2]
    assert found("T2 M6\nS1000 M3\nG43 H2 Z50\nG1 X-10", "no_g43") == []


def test_h_mismatch():
    assert found("G43 H7 Z50", "h_mismatch") == [FIRST]
    assert found("G43 H1 Z50", "h_mismatch") == []


def test_travel_limit_linear():
    assert found("G0 X151", "travel_limit") == [FIRST]
    assert found("G0 X150", "travel_limit") == []


def test_travel_limit_uses_arc_extent():
    # From (140,0) to (140,40) around (140,20): CCW reaches X160, CW only X120.
    assert found("G0 X140 Y0\nG3 X140 Y40 J20", "travel_limit") == [FIRST + 1]
    assert found("G0 X140 Y0\nG2 X140 Y40 J20", "travel_limit") == []


def test_feed_limit():
    assert found("G1 X-10 F1001", "feed_limit") == [FIRST]
    assert found("G1 X-10 F1000", "feed_limit") == []


def test_spindle_limit():
    assert found("S8001", "spindle_limit") == [FIRST]
    assert found("S8000", "spindle_limit") == []


def test_no_program_end():
    assert found("G0 X-10", "no_program_end", end="") == [FIRST]
    assert found("G0 X-10", "no_program_end") == []
