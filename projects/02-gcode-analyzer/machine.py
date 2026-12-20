"""Machine and stock profile, loaded from a JSON file. Lengths in mm."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

Range = tuple[float, float]


@dataclass(frozen=True)
class Machine:
    rapid_mm_min: float
    tool_change_s: float
    max_feed_mm_min: float
    max_spindle_rpm: float
    stock: tuple[Range, Range, Range]  # X, Y, Z in work coordinates
    clearance_mm: float  # safe height above the stock top
    travel: dict[str, Range]  # "x"/"y"/"z", checked in work coordinates; may be empty


NUMBERS = {  # key -> may be zero
    "rapid_mm_min": False,
    "tool_change_s": True,
    "max_feed_mm_min": False,
    "max_spindle_rpm": False,
    "clearance_mm": True,
}


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"profile: {name} must be a number")
    return float(value)


def _ranges(value, name: str, required: str) -> dict[str, Range]:
    if not isinstance(value, dict) or not set(required) <= set(value) <= set("xyz"):
        raise ValueError(f'profile: {name} must be an object with "x", "y", "z" ranges')
    ranges = {}
    for axis, pair in value.items():
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"profile: {name}.{axis} must be [min, max]")
        low, high = (_number(v, f"{name}.{axis}") for v in pair)
        if low >= high:
            raise ValueError(f"profile: {name}.{axis} min must be below max")
        ranges[axis] = (low, high)
    return ranges


def parse_machine(data) -> Machine:
    if not isinstance(data, dict):
        raise ValueError("profile: top level must be an object")
    required = {*NUMBERS, "stock_mm"}
    if missing := required - set(data):
        raise ValueError(f"profile: missing {', '.join(sorted(missing))}")
    if unknown := set(data) - required - {"travel_mm"}:
        raise ValueError(f"profile: unknown key {', '.join(sorted(unknown))}")

    values = {}
    for key, zero_ok in NUMBERS.items():
        values[key] = _number(data[key], key)
        if values[key] < 0 or (values[key] == 0 and not zero_ok):
            raise ValueError(f"profile: {key} must be {'zero or more' if zero_ok else 'positive'}")
    stock = _ranges(data["stock_mm"], "stock_mm", "xyz")
    travel = _ranges(data.get("travel_mm", {}), "travel_mm", "")
    return Machine(stock=(stock["x"], stock["y"], stock["z"]), travel=travel, **values)


def load_machine(path: str | Path) -> Machine:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"profile: invalid JSON, {exc}") from exc
    return parse_machine(data)
