# G-code analyzer MCP server

In progress. Step 1 is done: a parser and modal interpreter for Fanuc-style 3-axis
milling programs, with the [LinuxCNC G-code docs](https://linuxcnc.org/docs/html/gcode.html)
as the written reference. Time estimate, risk rules and the MCP server are not built yet.

## Setup (Windows)

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
```

## Usage

```python
from interpreter import interpret

program = interpret(text, skip_block_delete=False)
program.moves, program.events, program.issues, program.incomplete
```

## Supported

G0-G3 (XY arcs with I/J or R, helical Z), G4, G17, G20/G21, G90/G91, G91.1, G94,
G40, G43/G49, G80, G54-G59 (noted only), T, M6, S, F, M3/M4/M5, M8/M9, M2/M30.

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
