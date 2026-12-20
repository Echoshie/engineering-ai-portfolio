"""XY arc geometry following the LinuxCNC G2/G3 rules."""

import math

from model import Arc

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
