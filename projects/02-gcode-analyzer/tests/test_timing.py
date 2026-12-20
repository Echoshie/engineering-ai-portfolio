"""Times with rapid 6000 mm/min (100 mm/s), tool change 5 s, max feed 1000 mm/min."""

import math

import pytest

from interpreter import interpret
from machine import parse_machine
from test_machine import GOOD
from timing import estimate_time

MACHINE = parse_machine(GOOD)


def time_of(body):
    return estimate_time(interpret("G21 G90 G17\n" + body + "\nM30"), MACHINE)


def test_full_program_by_hand():
    # T1 change 5 s. The first rapid has an unknown start. Rapid +300 X, +100 Y: 3 s.
    # G1 +100 mm at F600: 10 s. G4 P2000: 2 s. T2 change 5 s. G1 +100 mm: 10 s.
    result = time_of("T1 M6\nG0 X0 Y0\nG0 X300 Y100\nG1 X400 F600\nG4 P2000\nT2 M6\nG1 X500\nM0")
    assert (result.rapid_s, result.cutting_s, result.dwell_s, result.tool_change_s) == (3, 20, 2, 10)
    assert result.timed_s == 35
    assert result.per_tool == {1: 20, 2: 15}
    assert [u.line for u in result.untimed] == [3] and not result.complete
    assert result.program_stops == 1


def test_not_complete_without_moves():
    assert time_of("G0 X0 Y0 Z0\nG0 X1").untimed  # the first move is never timed
    assert not time_of("T1 M6\nG4 X1").complete  # no moves


def test_arc_and_helix_length():
    # Full circle r=10 at F600 (10 mm/s).
    circle = time_of("G0 X0 Y0 Z0\nG2 I10 F600")
    assert circle.cutting_s == pytest.approx(20 * math.pi / 10)
    # Half circle r=10 with 10 mm of Z: sqrt((10 pi)^2 + 10^2) mm.
    helix = time_of("G0 X0 Y0 Z0\nG3 X20 Z-10 I10 F600")
    assert helix.cutting_s == pytest.approx(math.hypot(10 * math.pi, 10) / 10)


def test_feed_is_capped_at_machine_maximum():
    assert time_of("G0 X0 Y0 Z0\nG1 X100 F5000").cutting_s == pytest.approx(6)


@pytest.mark.parametrize(
    "body, reason",
    [
        ("G0 X0 Y0 Z0\nG1 X10", "unknown or zero feed"),
        ("G0 X0 Y0 Z0\nG2 X10 F100", "arc could not be computed"),
        ("G0 X0 Y0 Z0\nG91 G28 Z0\nG1 Z5 F100", "unknown start or end position"),
    ],
)
def test_untimed_moves(body, reason):
    result = time_of(body)
    assert result.untimed[-1].reason == reason and not result.complete


def test_unsupported_code_makes_time_incomplete():
    assert not time_of("G41 D1").complete


def test_unmoved_unknown_axis_does_not_block_timing():
    # Z is never set: the second move is still 100 mm in X.
    result = time_of("G0 X0 Y0\nG0 X100")
    assert result.rapid_s == 1 and [u.line for u in result.untimed] == [2]
