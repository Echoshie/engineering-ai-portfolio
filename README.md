# Engineering AI Portfolio

AI agents and ML tools for manufacturing and robotics problems. In each project the numbers come
from tested code, the language model works on top of them, and the limitations are stated.

## Projects

### 02 - [G-code analyzer](projects/02-gcode-analyzer) (MCP server)

Claude can estimate the machining time of a 3-axis milling program, list tool changes and point to
risky lines. Anything that could not be timed or checked is reported. Tested on synthetic programs
only; not a safety tool.

`Python` `MCP` `G-code` `pytest`

<a href="projects/02-gcode-analyzer"><img src="projects/02-gcode-analyzer/docs/toolpath.png" width="640" alt="Toolpath with risky moves in red"></a>

### 01 - [Predictive maintenance](projects/01-predictive-maintenance)

Machine failure prediction on a synthetic CNC benchmark (AI4I 2020) with physical limit checks, and
a Claude-written maintenance report that code rejects if it contains numbers missing from the data.

`Python` `scikit-learn` `Claude`

<a href="projects/01-predictive-maintenance"><img src="projects/01-predictive-maintenance/docs/demo.svg" width="640" alt="A test row turned into a checked maintenance report"></a>

### 00 - [Agent dashboard](projects/00-agent-dashboard)

Local web app to watch and talk to Claude Code agents: who started which, status, current tool and
token use.

`Python` `FastAPI` `JavaScript` `Server-Sent Events`

<a href="projects/00-agent-dashboard"><img src="projects/00-agent-dashboard/docs/screenshot.jpg" width="640" alt="Agent map in the dashboard"></a>

## Next

Vision-based quality inspection, then an assistant that combines the tools. See
[ROADMAP.md](ROADMAP.md) for status and [SKILLS.md](SKILLS.md) for the skills used.

## Layout

```
projects/         one folder per project, each with its own README and requirements
.claude/agents/   Claude Code subagents used to build this repo
```

| Agent | Role |
|---|---|
| `researcher` | Researches datasets, methods and libraries; cites sources |
| `coder` | Writes and runs project code |
| `reviewer` | Reviews changes for bugs, leakage and readability |
