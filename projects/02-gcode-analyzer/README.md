# G-code analyzer MCP server

In progress. A parser and modal interpreter for Fanuc-style 3-axis milling programs
([LinuxCNC G-code docs](https://linuxcnc.org/docs/html/gcode.html) as the written reference),
a time estimate, risk rules and an MCP server that lets Claude call them.

## Setup (Windows)

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
```

## MCP server

`server.py` runs over stdio. Register it with Claude Code from any terminal. Replace
`<repo>` with the folder of this repository and `<nc-folder>` with the full path of the
folder that holds your NC files (quote paths that contain spaces):

```
claude mcp add gcode-analyzer -e GCODE_DIR=<nc-folder> -- <repo>\projects\02-gcode-analyzer\.venv\Scripts\python.exe <repo>\projects\02-gcode-analyzer\server.py
```

Without `-e GCODE_DIR=...` the server reads the `examples/` folder. Then ask, for
example: "Analyze risky_plate.nc and list its risks."

| Tool | Returns |
|---|---|
| `analyze_program(file, profile)` | Time breakdown, time per tool, risk and issue counts |
| `list_risks(file, profile, offset, limit)` | Risks by line (paged), checks that could not be done |
| `list_tool_changes(file, profile, offset, limit)` | M6 tool changes and their total time |

`profile` is optional: a machine JSON file in the same folder. The default is
`machine_example.json`, which does not describe a real machine.

File access: only `.nc .tap .gcode .ngc .txt` programs and `.json` profiles inside
`GCODE_DIR`, up to 2 MB. Absolute paths, `..` and links that leave the folder are rejected.
Issue messages can quote short pieces of the file, so treat them as data.

`examples/` holds two **synthetic** programs written for this project:
`clean_plate.nc` (no risk found) and `risky_plate.nc` (deliberate mistakes). Do not run
either on a machine.

## Python usage

```python
from interpreter import interpret
from machine import load_machine
from risks import check_risks
from timing import estimate_time

program = interpret(text, skip_block_delete=False)
machine = load_machine("machine_example.json")
estimate = estimate_time(program, machine)  # .timed_s, .per_tool, .untimed, .complete
report = check_risks(program, machine)      # .risks, .unchecked, .complete
```

## Supported

G0-G3 (XY arcs with I/J or R, helical Z), G4, G17, G20/G21, G90/G91, G91.1, G94,
G40, G43/G49, G80, G54-G59 (noted only), T, M6, S, F, M0/M1, M3/M4/M5, M7/M8/M9, M2/M30.

Anything else is reported as an issue. `program.incomplete` is then True.

## Assumptions and limitations

- Lengths are in mm, feeds in mm/min.
- An axis position is `None` until the program sets it. It becomes `None` again after
  blocks whose end position cannot be known (homing, offset changes, canned cycles,
  unreadable blocks). M6 makes Z unknown and stops the spindle.
- Without G20/G21 or G90/G91, mm and G90 are assumed and a warning is reported.
- G4 `P` without a decimal point is milliseconds, with one it is seconds (Fanuc style).
  LinuxCNC always reads `P` as seconds.
- Work offset and tool length values are not applied.
- G41/G42 moves keep the programmed path, without compensation.

## Machine profile

See `machine_example.json` (illustrative values, not a real machine). `travel_mm` is
optional. It is compared with **work coordinates**, because the program does not tell where
the work offset sits in the machine. Enter the limits relative to the work zero.

## Time estimate

- Cutting: path length (including helical Z) / feed, capped at the machine maximum.
- Rapid: all axes move at once, so the longest axis travel / rapid rate.
- Plus dwells and a fixed tool change time. Motion to the change position is not included.
- No acceleration model, so real cycle times are longer. M0/M1 waiting is not included.
- Moves that cannot be timed are listed in `untimed`, and `complete` is False. This is
  normal for the first moves of a program and after a tool change.

## Risk checks

G0 into the stock, low G0 XY move over the stock, cutting with spindle off or without feed,
cutting after M6 without a new G43, H not matching the tool, travel, feed and spindle
limits, missing program end. A check that needs an unknown position is listed in `unchecked`.

Limits of these checks:

- The stock is not updated as material is removed: a G0 inside an already machined pocket
  is reported (false positive).
- The tool is a point. Its diameter is ignored, so near misses at the stock sides are missed.
- G0 is checked as a straight line. Controls with non-interpolated rapids follow another path.
- The stock box and travel limits apply to G54. Under other work offsets these checks are
  listed as unchecked.
- Programs with `/` lines are checked both with and without them. Time and tool changes are
  given with the lines run.
- Tool length compensation means G43 with a non-zero H issued after the last M6.
- Touching the stock box counts as entering it. A straight upward G0 is treated as a safe
  retract.
- Spindle, feed and G43 risks are reported at the first move of each affected run. A tool
  change or a change of that state starts a new run.
