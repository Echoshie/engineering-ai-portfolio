"""Agent Dashboard server. Binds to localhost only."""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.datastructures import Headers, MutableHeaders

from . import agents, chat, config, uploads
from .events import EventLog
from .transcripts import TranscriptReader
from .tree import build_tree

POLL_SECONDS = 0.3
TREE_SECONDS = 2  # tokens and 'quiet' change without new events
FEED_SNAPSHOT = 2000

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
    uploads.remove_old(config.UPLOADS_DIR)
    task = asyncio.create_task(follow_events())
    yield
    task.cancel()


app = FastAPI(title="Agent Dashboard", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

LOCAL_NAMES = {"127.0.0.1", "localhost"}


class LocalRequestsOnly:
    """Stop other websites from driving this server through the user's browser.

    The Host check blocks DNS rebinding; the Origin check blocks cross-site requests.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host, origin = headers.get("host", ""), headers.get("origin")
        if urlsplit(f"//{host}").hostname not in LOCAL_NAMES:
            return await JSONResponse({"detail": "Invalid host"}, 403)(scope, receive, send)
        if origin is not None and origin != f"http://{host}":
            return await JSONResponse({"detail": "Cross-origin request blocked"}, 403)(scope, receive, send)

        async def send_uncached(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_uncached)


app.add_middleware(LocalRequestsOnly)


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


@app.post("/api/uploads")
async def post_upload(name: str, request: Request):
    """The request body is the file itself."""
    try:
        return await uploads.save(config.UPLOADS_DIR, name, request.stream())
    except uploads.UploadError as error:
        raise HTTPException(400, str(error)) from error


class ChatRequest(BaseModel):
    agent: str
    message: str = Field(min_length=1, max_length=20_000)
    session_id: UUID | None = None
    model: Literal["haiku", "sonnet", "opus"] | None = None
    files: list[Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]] = Field(
        default=[], max_length=uploads.MAX_FILES)


chat_running = False
stop_chat = asyncio.Event()


@app.post("/api/chat/stop")
async def post_chat_stop():
    """Stop explicitly: a browser's aborted request does not always reach the server."""
    stop_chat.set()
    return {"stopping": chat_running}


@app.post("/api/chat")
async def post_chat(request: ChatRequest):
    """Run one chat message and stream the answer."""
    global chat_running
    known = {a["name"] for a in agents.list_agents(config.REPO_ROOT, config.CLAUDE_HOME) if not a["error"]}
    if request.agent != "main" and (request.agent not in known or request.agent.startswith("-")):
        raise HTTPException(404, "Unknown agent")
    paths = [uploads.find(config.UPLOADS_DIR, file_id) for file_id in request.files]
    if None in paths:
        raise HTTPException(404, "An attached file no longer exists. Attach it again")
    claude = chat.find_claude()
    if not claude:
        raise HTTPException(503, "Claude Code was not found on PATH")
    if chat_running:
        raise HTTPException(409, "Another chat message is still running")

    command = chat.build_command(
        claude,
        None if request.agent == "main" else request.agent,
        str(request.session_id) if request.session_id else None,
        request.model,
    )

    message = uploads.with_attachments(request.message, paths)

    async def stream():
        # Set here, not above: this body never runs if the client is already gone.
        global chat_running
        chat_running = True
        stop_chat.clear()
        session_id, done = None, False
        events = chat.run(command, message, config.REPO_ROOT, stop_chat)
        try:
            async for event in events:
                session_id = event.get("session_id") or session_id
                done = done or event["type"] == "done"
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            if session_id and not done:  # killed, so its own hooks will not report the end
                event_log.add({"ts": time.time(), "event": "Interrupt", "session_id": session_id, "summary": ""})
            chat_running = False
            await events.aclose()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/")
def index():
    return FileResponse(config.FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.FRONTEND_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning", timeout_graceful_shutdown=1)
