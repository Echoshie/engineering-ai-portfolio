# 02 - G-code analyzer (MCP server)

A wrong line in a CNC milling program can mean a crashed tool: a rapid move through the
stock, a cut with the spindle stopped, a tool change without new length compensation. This
project is an MCP server that lets Claude analyze a 3-axis milling program: estimate the
machining time, list tool changes and point to risky lines. The numbers and findings come
from deterministic Python code, not from the model, and whatever could not be timed or
checked is reported as such.

It is a learning and portfolio project, **not a safety tool**. Do not release a program to
a machine based on its output.

![XY and XZ toolpath of the risky example with flagged moves in red](docs/toolpath.png)

The picture shows `examples/risky_plate.nc`, a synthetic program with deliberate mistakes.

## Setup (Windows, Python 3.13)

Run in this folder:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
```

## Usage with Claude Code

Register the server. Replace `<repo>` with the folder of this repository and `<nc-folder>`
with the full path of the folder that holds your NC files (quote paths with spaces):

```
claude mcp add gcode-analyzer -e GCODE_DIR=<nc-folder> -- <repo>\projects\02-gcode-analyzer\.venv\Scripts\python.exe <repo>\projects\02-gcode-analyzer\server.py
```

Without `-e GCODE_DIR=...` the server reads `examples/`. Then ask, for example:
"Analyze risky_plate.nc, list its risks and tool changes."

To draw a program without Claude:

```
.venv\Scripts\python plot_toolpath.py examples\risky_plate.nc --out docs\toolpath.png
```

## Tools

| Tool | Returns |
|---|---|
| `analyze_program(file, profile)` | Time breakdown, time per tool, risk and issue counts |
| `list_risks(file, profile, offset, limit)` | Risks by line (paged), checks that could not be done |
| `list_tool_changes(file, profile, offset, limit)` | M6 tool changes and their total time |

`profile` is an optional machine JSON file in the G-code folder: rapid rate, tool change
time, feed and spindle limits, stock box, clearance height and optional travel limits. The
default is [`machine_example.json`](machine_example.json); its values are **illustrative**
and do not describe a real machine.

The server only reads `.nc .tap .gcode .ngc .txt` programs and `.json` profiles inside
`GCODE_DIR`, up to 2 MB. Absolute paths, `..` and links leaving the folder are rejected.
Messages can quote short pieces of a file, so treat them as data.

## Risk checks

- G0 into the stock, or a G0 XY move over it below the clearance height
- Cutting with the spindle off or without feed
- Z moves or cuts without tool length compensation; G43 without H; H not matching the tool
- Travel, feed and spindle limits
- Missing program end

## Results

A headless Claude Code run on `risky_plate.nc` called all three tools and reported:

- time: "at least 15.5 s, 3 moves not timed"
- 2 tool changes
- 4 errors and 4 warnings

The second example, `clean_plate.nc`, gives no findings, but still 2 checks that cannot be
done (unknown start position, unknown Z after a tool change), so it is not called clean.
Both programs are **synthetic** and written for this project. Do not run them on a machine.

## How it is verified

- `pytest`: small programs with hand-calculated expected values for the parser, arc
  geometry, timing and risk rules.
- A regression test for each missed risk or misleading "complete" result found in a code
  review.
- MCP tools tested with the SDK client, including rejected paths and one real stdio call.

**Not verified:** the time estimate has never been compared with a real machine or CAM
software, and the risk checks have not been tried on production programs.

## Dialect assumptions

The written reference is the
[LinuxCNC G-code documentation](https://linuxcnc.org/docs/html/gcode.html). The target is
Fanuc-style programs, but **behavior was not verified against a Fanuc manual**.

- G4 `P` without a decimal point is read as milliseconds, with one as seconds, `X` as
  seconds. LinuxCNC always reads `P` as seconds. A warning is reported.
- Without G20/G21 or G90/G91, mm and G90 are assumed, with a warning.
- Lines starting with `/` are run by default; risks are checked both with and without them.
- M6 stops the spindle and makes the Z position unknown.

Supported: G0-G3 (XY arcs with I/J or R, helical Z), G4, G17, G20/G21, G90/G91, G91.1,
G94, G40, G43/G49, G80, G54-G59, T, M6, S, F, M0/M1, M3/M4/M5, M7/M8/M9, M2/M30. Anything
else (canned cycles, cutter compensation, G28/G53/G92, macros, rotary axes) is reported
and marks the result incomplete.

## Limitations

- **Time:** path length / feed, rapids at full rate with all axes moving at once, dwells and
  a fixed tool change time. No acceleration model, so real cycles are longer. Waiting at
  M0/M1 and motion to the tool change position are not included.
- **Unknown positions:** the start position is never assumed, so the first moves and the
  first Z move after a tool change are usually not timed or not checked.
- **Stock** is a box that is not updated as material is removed: a G0 inside a machined
  pocket is a false positive.
- **Tool** is a point. Diameter and holder are ignored, so near misses are missed.
- **G0** is checked as a straight line; machines with non-interpolated rapids take another
  path. A straight upward G0 is treated as a safe retract.
- **Offsets:** work offset and tool length values are unknown. The stock box applies to G54
  only; travel limits are compared in work coordinates, not machine coordinates.
- Repeated spindle, feed and length compensation findings are reported once, at the first
  affected move.
