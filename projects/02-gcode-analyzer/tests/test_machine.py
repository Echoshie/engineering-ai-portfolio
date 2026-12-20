from pathlib import Path

import pytest

from machine import load_machine, parse_machine

EXAMPLE = Path(__file__).parents[1] / "machine_example.json"
GOOD = {
    "rapid_mm_min": 6000,
    "tool_change_s": 5,
    "max_feed_mm_min": 1000,
    "max_spindle_rpm": 8000,
    "clearance_mm": 5,
    "stock_mm": {"x": [0, 100], "y": [0, 80], "z": [-20, 0]},
}


def test_example_file_loads():
    machine = load_machine(EXAMPLE)
    assert machine.stock == ((0, 100), (0, 80), (-20, 0)) and machine.travel["z"] == (-100, 200)


def test_travel_is_optional():
    assert parse_machine(GOOD).travel == {}


@pytest.mark.parametrize(
    "change, message",
    [
        ({"rapid_mm_min": 0}, "rapid_mm_min must be positive"),
        ({"tool_change_s": -1}, "tool_change_s must be zero or more"),
        ({"max_feed_mm_min": "fast"}, "max_feed_mm_min must be a number"),
        ({"max_spindle_rpm": True}, "max_spindle_rpm must be a number"),
        ({"stock_mm": {"x": [0, 1], "y": [0, 1]}}, "stock_mm must be"),
        ({"stock_mm": {"x": [1, 0], "y": [0, 1], "z": [0, 1]}}, "stock_mm.x min must be below max"),
        ({"travel_mm": {"x": [0]}}, r"travel_mm.x must be \[min, max\]"),
        ({"rapid": 1}, "unknown key rapid"),
    ],
)
def test_invalid_profile(change, message):
    with pytest.raises(ValueError, match=message):
        parse_machine(GOOD | change)


def test_missing_key_and_bad_json(tmp_path):
    with pytest.raises(ValueError, match="missing"):
        parse_machine({})
    path = tmp_path / "bad.json"
    path.write_text("{")
    with pytest.raises(ValueError, match="invalid JSON"):
        load_machine(path)
