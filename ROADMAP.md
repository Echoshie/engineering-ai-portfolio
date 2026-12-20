# Roadmap

Status values: planned, in progress, done.

| # | Project | Goal | Status | Next step |
|---|---|---|---|---|
| 00 | [Agent dashboard](projects/00-agent-dashboard) | Watch and talk to Claude Code agents in a local web app (hooks, FastAPI) | done | None |
| 01 | Predictive maintenance | Predict CNC machine failure (AI4I 2020) and have an agent write a maintenance report | in progress | Review and commit the model baseline, then build the prediction tool |
| 02 | G-code analyzer MCP server | Let Claude call a tool that estimates machining time and finds risky moves and tool changes | planned | Define the supported G-code subset |
| 03 | Vision quality inspection | Detect defects with OpenCV/ML and have an agent write a nonconformance report | planned | Choose a dataset |
| 04 | Factory assistant | One orchestrator agent that combines 01-03 (Agent SDK / API) | planned | Starts after 01-03 |
