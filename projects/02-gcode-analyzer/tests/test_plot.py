import sys

import pytest

import plot_toolpath
from interpreter import interpret


def test_polyline_skips_unknown_positions_and_follows_arcs():
    program = interpret("G21 G90\nG0 X0 Y0\nG0 Z5\nF100\nG3 X20 Y0 I10\nM30")
    first, plunge, arc = program.moves
    assert plot_toolpath.polyline(first, "XY") is None
    assert plot_toolpath.polyline(plunge, "XZ") is None  # Z start unknown
    points = plot_toolpath.polyline(arc, "XY")
    assert points[len(points) // 2] == pytest.approx((10, -10))  # CCW goes below the chord


def test_command_line_writes_png(tmp_path, monkeypatch):
    out = tmp_path / "plot.png"
    example = plot_toolpath.HERE / "examples" / "risky_plate.nc"
    monkeypatch.setattr(sys, "argv", ["plot", str(example), "--out", str(out)])
    plot_toolpath.main()
    assert out.read_bytes().startswith(b"\x89PNG")
