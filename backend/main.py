"""
Deal Catcher AI Agent — FastAPI backend entry point.

Run from the project root:
    uvicorn backend.main:app --reload --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from backend.limiter import limiter
from backend.routers import admin_router, auth_router, config_router, reports_router, scans_router


# ── Lifespan ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    import asyncio
    import os
    import secrets

    from backend.config import ENV_PATH
    from backend.services.config_service import safe_set_key
    from backend.services.event_bus import event_bus

    if not ENV_PATH.exists():
        import warnings
        warnings.warn(
            f".env not found at {ENV_PATH}. "
            "Config reads will use defaults; PATCH writes will create the file.",
            stacklevel=1,
        )

    # Auto-generate JWT_SECRET on first startup and persist it to .env.
    # safe_set_key() also updates os.environ so all subsequent reads are live.
    if not os.getenv("JWT_SECRET"):
        safe_set_key(ENV_PATH, "JWT_SECRET", secrets.token_hex(32))

    # Give the EventBus a reference to the running loop so background tasks
    # can push events thread-safely via loop.call_soon_threadsafe().
    event_bus.set_loop(asyncio.get_running_loop())

    # ── Database initialisation ───────────────────────────────────────────────
    # Import here (not at module top) so load_dotenv() in config.py has already
    # populated os.environ before database.py reads DATABASE_URL.
    from backend.database import Base, engine
    import backend.models  # noqa: F401 — registers all ORM models with Base
    from src.auth_db import init_db as _init_auth_db

    # Create auth tables (users, sessions, reset_tokens) using the shared engine
    # so auth and North Data queries share a single connection pool.
    _init_auth_db(engine=engine)
    # Create ORM tables (north_data_companies, …) — idempotent.
    Base.metadata.create_all(bind=engine)

    yield
    # Shutdown: nothing to clean up at this phase.


# ── Application ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Deal Catcher AI Agent",
    version="2.0.0",
    description=(
        "FastAPI backend for the Deal Catcher Distressed M&A Intelligence Platform. "
        "Replaces the Streamlit subprocess orchestration with a proper REST API + SSE architecture."
    ),
    lifespan=lifespan,
    # Disable the default /docs redirect on root so Nginx can serve React on /.
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# ── Rate limiting ─────────────────────────────────────────────────────────────
# app.state.limiter must be set before any request is processed.
# The exception handler converts RateLimitExceeded → HTTP 429 JSON response.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]


# ── Middleware stack ──────────────────────────────────────────────────────────
# add_middleware() wraps in LIFO order — last call added = outermost layer.
# Desired request flow: CORS → SlowAPI → route handlers.
# SlowAPI is added first (inner); CORS is added second (outer) so that even
# 429 responses carry the correct Access-Control-Allow-Origin header.
app.add_middleware(SlowAPIMiddleware)

# ── CORS ─────────────────────────────────────────────────────────────────────
# Origins:
#   • localhost:5173 — Vite dev server (React frontend, Phase B)
#   • localhost:3000 — Create React App fallback
#   • Production domain — unchanged from current deployment
#
# allow_credentials=True is required for httpOnly cookie auth (Phase A.2).

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "https://agent.dealcatcherai.com",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Scan-ID", "X-Requested-With"],
    expose_headers=["X-Scan-ID"],   # will be used by the SSE scan endpoint (Phase A.3)
)


# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(config_router.router,  prefix="/api")
app.include_router(auth_router.router,    prefix="/api")
app.include_router(scans_router.router,   prefix="/api")
app.include_router(admin_router.router,   prefix="/api")
app.include_router(reports_router.router, prefix="/api")


# ── Utility endpoints ─────────────────────────────────────────────────────────

@app.get("/health", tags=["health"], include_in_schema=False)
async def health() -> dict[str, str]:
    """Docker / Nginx health-check endpoint. Must respond 200 within 10 s."""
    return {"status": "ok", "service": "deal-catcher-api", "version": "2.0.0"}
