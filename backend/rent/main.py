"""FastAPI app. The dashboard, the browser extension and (later) the mobile app all talk to /api."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import (
    admin, ai as ai_api, applications, auth as auth_api, conversations, dossier, extension, geo, listings, notify, places, profiles,
    system,
)
from .auth import current_user
from .config import get_settings
from .db import init_db
from .seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("rent")

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    for problem in s.check():
        log.warning("CONFIG: %s", problem)
    log.info("mode=%s database=%s", s.mode, s.resolved_database_url.split("@")[-1].split("?")[0])
    init_db()
    seed()
    from .worker import ensure_source_states

    ensure_source_states()
    worker = None
    if s.run_worker:
        from .worker import Worker

        worker = Worker()
        await worker.start()
    yield
    if worker:
        await worker.stop()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="rent — Paris rental hunter", version="0.2.0", lifespan=lifespan,
                  docs_url="/api/docs" if s.local else None, redoc_url=None, openapi_url="/api/openapi.json" if s.local else None)
    app.add_middleware(GZipMiddleware, minimum_size=2000)  # map layers shrink ~5x
    # the browser extension calls /api/ext/* with its own Bearer token (no cookies) from its
    # chrome-extension:// or moz-extension:// origin
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_origin_regex=r"^(chrome|moz)-extension://[a-zA-Z0-9-]+$",
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["content-type", "authorization", "x-requested-with", "x-rent-version"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if s.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # public: /api/health, /api/auth/*, /api/ext/pair. Everything else needs a session or a token
    # (each router declares USER / ADMIN / current_device on its endpoints).
    for module in (auth_api, system, extension, listings, profiles, dossier, applications, conversations, notify, ai_api, places, admin):
        app.include_router(module.router, prefix="/api")
    app.include_router(geo.router, prefix="/api", dependencies=[Depends(current_user)])

    if FRONTEND_DIST.exists():  # serve the built dashboard (npm run build) from the same port
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                from fastapi import HTTPException

                raise HTTPException(404, "not found")
            file = FRONTEND_DIST / path
            if path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
                return FileResponse(file)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
