"""Agent Dashboard server. Binds to localhost only."""

from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import agents, config

app = FastAPI(title="Agent Dashboard", docs_url=None, redoc_url=None, openapi_url=None)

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


@app.get("/")
def index():
    return FileResponse(config.FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.FRONTEND_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
