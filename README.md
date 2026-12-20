# Engineering AI Portfolio

Applied AI projects for manufacturing and robotics.

## Focus areas

- Predictive maintenance and condition monitoring
- Machine learning for manufacturing data
- Robotics

## Layout

```
projects/         one folder per project, each with its own README
.claude/agents/   Claude Code subagents used in this repo
```

## Agents

| Agent | Role |
|---|---|
| `researcher` | Researches datasets, methods and libraries; cites sources |
| `coder` | Writes and runs project code |
| `reviewer` | Reviews changes for bugs, leakage and readability |

## Projects

| Project | Description |
|---|---|
| [Agent Dashboard](projects/00-agent-dashboard) | Local web app to watch and talk to Claude Code agents |
| [Predictive maintenance](projects/01-predictive-maintenance) | Failure prediction on synthetic CNC data with a checked LLM maintenance report |
| [G-code analyzer](projects/02-gcode-analyzer) | MCP server that lets Claude estimate milling time and find risky lines in NC programs |

See [ROADMAP.md](ROADMAP.md) for what comes next and [SKILLS.md](SKILLS.md) for the skills used.
