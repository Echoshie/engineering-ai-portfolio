# CV bullets and post drafts

One section per finished project.

## 00 Agent dashboard

**CV bullets**
- Built a local web app to monitor and control multi-agent Claude Code workflows with Python, FastAPI,
  Server-Sent Events and JavaScript, showing each agent's parent, status, current tool and token use live.
- Designed an event pipeline based on Claude Code hooks that keeps logging while the dashboard is
  offline and handles parallel writes on Windows, covered by 29 automated test cases (pytest).

**LinkedIn draft**

When several AI agents work on one task, it quickly becomes hard to see who is doing what. I built a
local dashboard with Python and FastAPI that shows which Claude Code agent started which, what each one
is doing right now and how many tokens it uses. Next, I am connecting agents like these to manufacturing
problems, starting with predictive maintenance for CNC machines.
