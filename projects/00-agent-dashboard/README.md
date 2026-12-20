# Agent Dashboard

A local web app for watching and talking to Claude Code agents. It shows which agents
exist, which agent started which, what each one is doing now, and how many tokens it used.

![The dashboard after the main session started the reviewer agent](docs/screenshot.jpg)

## Features

- **Agents:** name, model, description and tools, read from `.claude/agents/*.md`
- **Sessions:** a tree of each session and its subagents at any depth, with status, current tool and tokens
- **Live events:** prompts, tool calls and results as they happen; click an agent in the tree to filter
- **Chat:** talk to one agent, with streamed answers, follow-up messages and a stop button

## Setup

You need Python 3.11 or later and [Claude Code](https://code.claude.com/docs) on your `PATH`.
In PowerShell, from this folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python hooks\install_hooks.py
.venv\Scripts\python -m backend.main
```

Open <http://127.0.0.1:8765> and use Claude Code in this repository as usual.

The installer writes to `.claude/settings.local.json`, which Git ignores, so only sessions in
this repository are logged. Remove the hooks with `hooks\install_hooks.py --uninstall`.

## How it works

```
Claude Code ── hooks ──> data/events.jsonl ──┐
.claude/agents/*.md ─────────────────────────┼──> FastAPI ── SSE ──> browser
session transcripts (tokens, launch data) ───┘       └── chat: claude -p
```

1. **Hooks write to a file, not to the server.** Events are kept while the dashboard is closed.
   Hooks for frequent events run in the background, so they do not slow Claude down. Parallel
   hooks take a file lock, because appends on Windows are not atomic.
2. **The tree comes from joining two sources.** The hook for a new subagent does not name its
   parent. The subagent's metadata file names the tool call that launched it, and the event log
   knows which agent made that call.
3. **Chat runs headless Claude Code** (`claude -p --agent <name>`) and forwards its JSON stream.
   Follow-up messages resume the same session.

| Path | Role |
|---|---|
| `hooks/log_event.py` | Writes one short record per event (standard library only) |
| `backend/events.py` | Follows the event file |
| `backend/tree.py` | Builds the session tree |
| `backend/transcripts.py` | Reads tokens and metadata; all transcript format knowledge is here |
| `backend/chat.py` | Runs and stops headless Claude Code |
| `frontend/` | One page in plain HTML, CSS and JavaScript |

## Usage limits

Watching agents costs nothing. **Every chat message is a real Claude run** and counts toward
your plan limits. Follow-ups send the whole conversation again, mostly from cache. To limit
this, one message runs at a time, each run stops after 10 turns, and you can pick a smaller model.

## Security and privacy

- The server listens on `127.0.0.1` and rejects requests from other hosts or origins.
- Chat never skips permissions. Tools that would need your approval are denied.
- The event log stays in `data/`, which Git ignores. It holds short summaries of prompts, tool
  inputs and answers, but not tool output. Common secret patterns are masked; this is best effort.

## Limitations

- Chat starts a new session with the chosen agent. It cannot message a subagent that is already running.
- The tree only includes sessions started after the hooks were installed.
- Claude Code does not report whether a subagent succeeded. "Failed" means its launch call failed
  or the session's turn ended with an API error.
- A session that is killed shows as running until it has been quiet for 15 minutes.
- The transcript format is internal to Claude Code, so an update can break token counts and nesting.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a fake Claude process, so they do not use your plan.
