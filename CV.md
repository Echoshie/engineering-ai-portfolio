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

## 01 Predictive maintenance

**CV bullets**
- Built a machine-failure classifier with Python and scikit-learn on a synthetic CNC benchmark
  (AI4I 2020, 3.4 % failures), catching 55 of 68 test failures with 2 false alarms (PR-AUC 0.895).
- Added an LLM maintenance report with Claude, grounded in model output and physical limit checks,
  with a code guardrail that rejects numbers missing from the data; 8 of 8 test situations passed.

**LinkedIn draft**

A language model can write a convincing maintenance report, and it can also invent the numbers in it.
In my predictive maintenance project, Python computes the failure risk and the physical limit checks,
Claude only writes the text, and code rejects any report with a number that is not in the data (the
dataset is synthetic, so this shows the method, not performance on a real machine).

## 02 G-code analyzer

**CV bullets**
- Built an MCP server in Python that lets Claude analyze 3-axis milling G-code: machining time estimate,
  tool changes and rule-based risk checks (rapids into stock, missing tool length compensation, limits).
- Wrote a G-code parser and modal interpreter that reports what it cannot time or check, covered by 138
  automated tests, including regressions for missed risks found in code review.

**LinkedIn draft**

A risk checker that says "no problems found" is dangerous if it silently skipped half of the program.
I built an MCP server that lets Claude analyze CNC milling programs: Python does the parsing, time
estimate and risk checks, and every result says what could not be checked. It was tested on synthetic
programs only, and the time estimate has not yet been compared with a real machine.
