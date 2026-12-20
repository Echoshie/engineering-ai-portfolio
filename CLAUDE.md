# Engineering AI Portfolio

@PERSONAL.md

## Mission
Build AI agents and ML tools that solve believable manufacturing and robotics problems, not toy demos.
Every project must teach a transferable skill, solve a real shop-floor type of problem, and end with
something to show: clean code, a README with a demo image or GIF, and 1-2 CV bullets.

## Where things are
- `ROADMAP.md`: project list, status and next step. Read it before starting project work.
- `SKILLS.md`: practiced skills and the project where each was used.
- `CV.md`: CV bullets and LinkedIn drafts for finished projects.
- `projects/NN-name/`: one folder per project, each with its own README, requirements and `.venv`.
- `.claude/agents/`: the `researcher`, `coder` and `reviewer` subagents.

## Working rules
- Explain in Turkish. Write code, comments, commits and docs in English.
- Show a short plan before big changes and wait for OK. Suggest roadmap improvements when useful.
- Teach: explain each new concept in max 5 lines (what it is, why we use it).
- Use the subagents where it makes sense and say which agent is doing what.
  Typical order: `researcher` (sources), `coder` (implementation), `reviewer` (bugs, leakage, readability).
- Keep token usage low: do not read whole folders, skip `.venv/` and `data/`, filter logs, keep
  summaries short. Prefer Sonnet-level work unless the task is really hard.
- Commit after each working step, with a message that says what changed and why.

## When a project is finished
1. Tests pass and the README has setup, results, limitations and a demo image or GIF.
2. Update `ROADMAP.md`, `SKILLS.md`, `CV.md` and the project table in `README.md`.
3. Ask 3 short questions that check understanding of the important parts, interview style.

## Privacy
- This repo is public. Personal career context belongs only in `PERSONAL.md`, which is gitignored.
- Tracked files hold only project and technical information.
- Never commit secrets, API keys or `.env` files.
- Report only measured results. State when data is synthetic.
