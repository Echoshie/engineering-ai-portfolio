"""Agent Dashboard server. Binds to localhost only."""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import agents, config
from .events import EventLog
from .transcripts import TranscriptReader
from .tree import build_tree

POLL_SECONDS = 0.3
TREE_SECONDS = 2  # tokens and 'quiet' change without new events
FEED_SNAPSHOT = 200

log = logging.getLogger(__name__)
event_log = EventLog(config.EVENTS_FILE)


reader = TranscriptReader()
tree: list[dict] = []


async def follow_events():
    global tree
    last_build = 0.0
    while True:
        try:
            added = event_log.poll()
            if added or time.monotonic() - last_build > TREE_SECONDS:
                # File reads run in a thread so a large transcript cannot stall the server.
                tree = await asyncio.to_thread(build_tree, list(event_log.events), reader)
                last_build = time.monotonic()
        except Exception:
            log.exception("Could not update the live view")
        await asyncio.sleep(POLL_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(follow_events())
    yield
    task.cancel()


app = FastAPI(title="Agent Dashboard", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

LOCAL_NAMES = {"127.0.0.1", "localhost"}


@app.middleware("http")
async def local_requests_only(request: Request, call_next):
    """Stop other websites from driving this server through the user's browser.

    The Host check blocks DNS rebinding; the Origin check blocks cross-site requests.
    """
    host = request.headers.get("host", "")
    origin = request.headers.get("origin")
    if urlsplit(f"//{host}").hostname not in LOCAL_NAMES:
        return JSONResponse({"detail": "Invalid host"}, status_code=403)
    if origin is not None and origin != f"http://{host}":
        return JSONResponse({"detail": "Cross-origin request blocked"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/agents")
def get_agents():
    return {
        "repo": config.REPO_ROOT.name,
        "agents": agents.list_agents(config.REPO_ROOT, config.CLAUDE_HOME),
    }


def sse(name: str, data) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/events")
async def stream_events():
    """Server-sent events: one snapshot, then new events and tree changes."""

    async def stream():
        seen = event_log.total
        yield sse("snapshot", list(event_log.events)[-FEED_SNAPSHOT:])
        sent_tree = None
        while True:
            if tree != sent_tree:
                sent_tree = tree
                yield sse("tree", sent_tree)
            await asyncio.sleep(POLL_SECONDS)
            new = event_log.since(seen)
            seen = event_log.total
            if new:
                yield sse("events", new)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/")
def index():
    return FileResponse(config.FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.FRONTEND_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning", timeout_graceful_shutdown=1)
