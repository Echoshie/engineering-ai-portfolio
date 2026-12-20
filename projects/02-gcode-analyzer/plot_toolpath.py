"""Draw the toolpath of an NC program in XY and XZ, with the stock box and risky moves.

    python plot_toolpath.py examples/risky_plate.nc --out docs/toolpath.png
"""

import argparse
import math
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from interpreter import interpret
from machine import Machine, load_machine
from model import Move, Program
from risks import check_risks

HERE = Path(__file__).resolve().parent
VIEWS = {"XY": (0, 1), "XZ": (0, 2)}  # indices of the drawn axes
RAPID, CUT, RISK = "#4a7fb5", "#222222", "#d62728"
ARC_STEP_DEG = 3
# Label positions to try, in points from the move.
OFFSETS = [(x * s, y * s) for s in (1, 2, 3) for x, y in
           ((0, 14), (0, -14), (24, 10), (-24, 10), (24, -10), (-24, -10))]


def polyline(move: Move, view: str) -> list[tuple[float, float]] | None:
    """Points of a move in one view, or None if its path is not known there."""
    a, b = VIEWS[view]
    needed = {a, b}
    if move.type.startswith("arc"):
        needed |= {0, 1}
        if move.arc is None:
            return None
    if any(move.start[i] is None or move.end[i] is None for i in needed):
        return None
    if not move.type.startswith("arc"):
        return [(move.start[a], move.start[b]), (move.end[a], move.end[b])]

    cx, cy = move.arc.centre
    first = math.atan2(move.start.y - cy, move.start.x - cx)
    sweep = math.radians(move.arc.sweep_deg) * (-1 if move.type == "arc_cw" else 1)
    steps = max(2, math.ceil(move.arc.sweep_deg / ARC_STEP_DEG))
    points = []
    for step in range(steps + 1):
        t = step / steps
        point = [cx + move.arc.radius * math.cos(first + t * sweep),
                 cy + move.arc.radius * math.sin(first + t * sweep),
                 None]
        if b == 2:
            point[2] = move.start.z + t * (move.end.z - move.start.z)
        points.append((point[a], point[b]))
    return points


def draw_view(ax, view: str, program: Program, machine: Machine, risky: set[int]) -> int:
    """Draw one view and return the number of moves that could not be drawn."""
    (x0, x1), (y0, y1) = (machine.stock[i] for i in VIEWS[view])
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="#eadfc8", ec="#9c8a5f", zorder=0))
    skipped, anchors = 0, {}
    for move in program.moves:
        points = polyline(move, view)
        if points is None:
            skipped += 1
            continue
        xs, ys = zip(*points)
        rapid, bad = move.type == "rapid", move.line in risky
        color = RISK if bad else RAPID if rapid else CUT
        style = "--" if rapid else "-"
        width = 2.4 if bad else 1.4
        zorder = 3 if bad else 2
        ax.plot(xs, ys, style, color=color, lw=width, zorder=zorder)
        if bad:
            flat = max(xs) - min(xs) < 1e-6 and max(ys) - min(ys) < 1e-6
            if flat:  # the move runs along the viewing direction
                ax.plot(xs[0], ys[0], "o", color=RISK, ms=7, zorder=4)
            middle = len(points) // 2
            anchor = (
                ((xs[0] + xs[1]) / 2, (ys[0] + ys[1]) / 2) if len(points) == 2 else points[middle]
            )
            anchors.setdefault((round(anchor[0], 3), round(anchor[1], 3)), []).append(move.line)
    ax.set_title(f"{view} view", loc="left", fontweight="bold")
    ax.set_xlabel("X (mm)")
    ax.set_ylabel(f"{view[1]} (mm)")
    ax.set_aspect("equal", adjustable="datalim")
    ax.margins(0.06, 0.3)
    ax.anchors = anchors
    return skipped


def place_labels(figure, ax):
    """Label risky moves, moving a label if it would cover an earlier one."""
    renderer = figure.canvas.get_renderer()
    boxes = []
    for point, lines in ax.anchors.items():
        for offset in OFFSETS:
            label = ax.annotate(
                ", ".join(f"L{n}" for n in lines), point, offset, textcoords="offset points",
                ha="center", va="center", color=RISK, fontsize=9, fontweight="bold", zorder=5,
                bbox={"fc": "white", "ec": RISK, "boxstyle": "round,pad=0.2"},
                arrowprops={"arrowstyle": "-", "color": RISK, "lw": 0.8},
            )
            label.update_positions(renderer)
            label.update_bbox_position_size(renderer)
            box = label.get_bbox_patch().get_window_extent(renderer).expanded(1.1, 1.2)
            inside = ax.get_window_extent(renderer)
            fits = inside.contains(box.x0, box.y0) and inside.contains(box.x1, box.y1)
            if fits and not any(box.overlaps(other) for other in boxes):
                break
            if offset != OFFSETS[-1]:
                label.remove()
        boxes.append(box)


def plot(program: Program, machine: Machine, title: str):
    report = check_risks(program, machine)
    risky = {risk.line for risk in report.risks}
    figure, axes = plt.subplots(2, 1, figsize=(11, 8.5), sharex=False)
    skipped = {view: draw_view(ax, view, program, machine, risky) for view, ax in zip(VIEWS, axes)}
    figure.suptitle(title, x=0.07, ha="left", fontsize=13)

    findings = "; ".join(f"L{r.line} {r.code}" for r in report.risks) or "none"
    notes = [
        f"Findings ({len(report.risks)}): {findings}",
        f"Not drawn (unknown position): {skipped['XY']} moves in XY, {skipped['XZ']} in XZ, "
        f"of {len(program.moves)}. Checks not done: {len(report.unchecked)}.",
    ]
    if program.incomplete:
        notes.append("Parts of the program were not interpreted.")
    text = "\n".join(textwrap.fill(note, 125) for note in notes)
    figure.text(0.07, 0.02, text, fontsize=9, va="bottom")
    handles = [
        Line2D([], [], color=RAPID, ls="--", label="rapid (G0)"),
        Line2D([], [], color=CUT, label="cut (G1-G3)"),
        Line2D([], [], color=RISK, lw=2.4, label="move with a finding (dashed: rapid)"),
        Rectangle((0, 0), 1, 1, fc="#eadfc8", ec="#9c8a5f", label="stock"),
    ]
    figure.legend(handles=handles, loc="upper right", ncols=4, bbox_to_anchor=(0.98, 0.985))
    figure.tight_layout(rect=(0.04, 0.09, 0.99, 0.93))
    figure.canvas.draw()  # fixes the final axis limits before labels are placed
    for ax in axes:
        place_labels(figure, ax)
    return figure


def main():
    parser = argparse.ArgumentParser(description="Plot the toolpath of an NC program.")
    parser.add_argument("program", type=Path)
    parser.add_argument("--profile", type=Path, default=HERE / "machine_example.json")
    parser.add_argument("--out", type=Path, default=Path("toolpath.png"))
    args = parser.parse_args()
    program = interpret(args.program.read_text(encoding="utf-8-sig", errors="replace"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    figure = plot(program, load_machine(args.profile), f"Toolpath of {args.program.name}")
    figure.savefig(args.out, dpi=130)
    plt.close(figure)
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
