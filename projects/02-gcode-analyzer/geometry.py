"""XY arc geometry following the LinuxCNC G2/G3 rules."""

import math

from model import Arc, Move

SAME_POINT = 1e-6  # mm


def radius_tolerance(radius: float, inch: bool) -> float:
    """Largest allowed radius error in mm.

    LinuxCNC rejects > 0.5 mm, or > 0.005 mm and > 0.1% of the radius.
    Its inch limits are 0.05 in and 0.0005 in.
    """
    upper, lower = (0.05 * 25.4, 0.0005 * 25.4) if inch else (0.5, 0.005)
    return min(upper, max(lower, 0.001 * radius))


def arc_from_centre(start, end, centre, cw: bool, inch: bool) -> Arc:
    """Arc from I/J. Equal start and end points give a full circle."""
    radius = math.dist(start, centre)
    end_radius = math.dist(end, centre)
    if radius < SAME_POINT:
        raise ValueError("arc radius is zero")
    if abs(radius - end_radius) > radius_tolerance(radius, inch):
        raise ValueError(f"radius is {radius:.4f} mm at the start but {end_radius:.4f} mm at the end")
    if math.dist(start, end) < SAME_POINT:
        return Arc(centre, radius, 360.0)
    a0 = math.atan2(start[1] - centre[1], start[0] - centre[0])
    a1 = math.atan2(end[1] - centre[1], end[0] - centre[0])
    sweep = (a0 - a1 if cw else a1 - a0) % math.tau
    return Arc(centre, radius, math.degrees(sweep))


def arc_from_radius(start, end, r: float, cw: bool, inch: bool) -> Arc:
    """Arc from R. Positive R gives up to 180 degrees, negative R the longer arc."""
    chord = math.dist(start, end)
    if chord < SAME_POINT:
        raise ValueError("R arc cannot end at its start point, use I/J for a full circle")
    radius, half = abs(r), chord / 2
    if radius < SAME_POINT or half - radius > radius_tolerance(radius, inch):
        raise ValueError(f"radius {radius:.4f} mm is too small for a {chord:.4f} mm chord")
    height = math.sqrt(max(radius**2 - half**2, 0.0))
    # The centre is left of the chord for a short CCW arc, right for a short CW arc.
    side = height * (-1 if cw else 1) * (1 if r > 0 else -1)
    ux, uy = (end[0] - start[0]) / chord, (end[1] - start[1]) / chord
    centre = ((start[0] + end[0]) / 2 - side * uy, (start[1] + end[1]) / 2 + side * ux)
    sweep = math.degrees(2 * math.asin(min(half / radius, 1.0)))
    return Arc(centre, max(radius, half), sweep if r > 0 else 360.0 - sweep)


def travel(move: Move, unknown_lines: set[int]) -> list[float | None]:
    """Signed X, Y, Z travel of a move. None means the distance is unknown.

    An axis unknown at both ends was not commanded, so it did not move, unless the
    line is in unknown_lines (incremental move from an unknown position).
    """
    deltas = []
    for start, end in zip(move.start, move.end):
        if start is None and end is None and move.line not in unknown_lines:
            deltas.append(0.0)
        elif start is None or end is None:
            deltas.append(None)
        else:
            deltas.append(end - start)
    return deltas


def arc_points(move: Move) -> list[tuple[float, float]]:
    """Start, end and the circle quadrant points the arc passes: its true XY extent."""
    arc = move.arc
    cx, cy = arc.centre
    direction = -1 if move.type == "arc_cw" else 1
    first = math.degrees(math.atan2(move.start.y - cy, move.start.x - cx))
    points = [move.start[:2], move.end[:2]]
    for quadrant in (0, 90, 180, 270):
        if ((quadrant - first) * direction) % 360 <= arc.sweep_deg:
            angle = math.radians(quadrant)
            points.append((cx + arc.radius * math.cos(angle), cy + arc.radius * math.sin(angle)))
    return points


def clip_segment(start, end, box) -> tuple[float, float] | None:
    """Part (t0, t1) of the segment start->end inside an axis-aligned box, or None.

    box is one (min, max) pair per axis. Touching the box counts as inside.
    """
    t0, t1 = 0.0, 1.0
    for a, b, (low, high) in zip(start, end, box):
        if abs(b - a) < SAME_POINT:
            if not low - SAME_POINT <= a <= high + SAME_POINT:
                return None
            continue
        near, far = sorted(((low - a) / (b - a), (high - a) / (b - a)))
        t0, t1 = max(t0, near), min(t1, far)
        if t0 > t1:
            return None
    return t0, t1
