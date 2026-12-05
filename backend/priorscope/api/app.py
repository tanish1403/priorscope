"""FastAPI application factory."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sqlalchemy import update

from .. import __version__
from ..config import Settings, load_settings
from ..db import Report, make_engine, make_sessionmaker, now
from . import advice, auth, ingest, library, modes, projects, providers, reports, settings as settings_api
from .deps import Runtime

STATIC = Path(__file__).resolve().parent.parent / "static"

# Windows reads file types from the registry, where .js is often "text/plain" (set by some editors and installers).
# Browsers refuse to run module scripts with that type, which gives a completely blank page. So never trust the OS here.
MEDIA_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
               ".json": "application/json", ".svg": "image/svg+xml", ".map": "application/json", ".png": "image/png",
               ".ico": "image/x-icon", ".woff2": "font/woff2", ".woff": "font/woff", ".txt": "text/plain",
               ".webmanifest": "application/manifest+json"}

NOT_BUILT_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Priorscope: interface not built</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{font:16px/1.6 system-ui,sans-serif;max-width:40rem;margin:12vh auto;padding:0 1rem;color:#1d1b17}
code{background:#eee;padding:.1rem .35rem;border-radius:4px}</style></head><body>
<h1>Priorscope is running, but its web interface is not built</h1>
<p>The server works; the page files are missing. This happens when the installer could not find Node.js.</p>
<ol><li>Install Node.js 20 or newer (Windows: <code>winget install OpenJS.NodeJS.LTS</code>), then open a <b>new</b> terminal.</li>
<li>In the Priorscope folder run the installer again (<code>install.cmd</code> on Windows, <code>./install.sh</code> otherwise).</li>
<li>Run <code>priorscope serve</code> again.</li></ol>
<p>Check on the server: <code>priorscope doctor</code>.</p></body></html>"""
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def all_routers():
    """The single list of routers; the access-control inventory test iterates it too."""
    return [auth.router, providers.router, settings_api.router, projects.router, reports.router, modes.router,
            advice.router, ingest.router, library.router]


def create_app(settings: Settings | None = None, transport=None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Priorscope", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    engine = make_engine(settings.db_path)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sm = make_sessionmaker(engine)
    app.state.runtime = Runtime(settings)
    app.state.transport = transport  # tests inject fake HTTP transports here
    app.state.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="priorscope-job")

    # Jobs do not survive a restart: mark anything unfinished as interrupted (user can retry).
    with app.state.sm() as db:
        db.execute(update(Report).where(Report.status.in_(["queued", "running"]))
                   .values(status="failed", error="Interrupted by a restart. Press Resume: papers already judged are kept.", finished_at=now()))
        db.commit()

    hosts = ["127.0.0.1", "localhost", "[::1]", "testserver"] + \
        [h for h in os.environ.get("PRIORSCOPE_ALLOWED_HOSTS", "").split(",") if h]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)  # blocks DNS-rebinding

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method in UNSAFE:
            origin = request.headers.get("origin")
            if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
                return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    for r in all_routers():
        app.include_router(r)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__}

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found."}, status_code=404)
        if not (STATIC / "index.html").is_file():
            return HTMLResponse(NOT_BUILT_PAGE, status_code=503)
        f = (STATIC / path).resolve()
        if path and f.is_file() and STATIC.resolve() in f.parents:
            return FileResponse(f, media_type=MEDIA_TYPES.get(f.suffix.lower()))
        return FileResponse(STATIC / "index.html", media_type="text/html")

    return app
