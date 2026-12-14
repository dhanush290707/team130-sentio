"""Main FastAPI application entry point for Sentio."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import get_settings
from backend.database import Base, SessionLocal, engine
from backend.models import entities  # noqa: F401
from backend.rag.retriever import _get_rag_index
from backend.routes import router as api_router
from backend.services.seeding import seed_cohort_for_session

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("sentio.api")

_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_EXEMPT_PATHS = {"/api/health", "/docs", "/redoc", "/openapi.json"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize schema, seed baseline synthetic cohort, and warm lightweight models."""
    logger.info("Starting Sentio API (%s mode)...", settings.environment)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        students, alerts = seed_cohort_for_session(db, demo_session_id=None)
        if students > 0:
            logger.info("Seeded baseline cohort: %d students, %d alerts", students, alerts)
    finally:
        db.close()
    try:
        rag_state = _get_rag_index()
        logger.info("FAISS knowledge base ready (%d university resources).", len(rag_state["resources"]))
    except Exception as exc:
        logger.warning("FAISS knowledge base warmup skipped: %s", type(exc).__name__)
    yield
    logger.info("Shutting down Sentio API.")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI-powered Early Warning System for Student Wellbeing (Track 02). "
        "Competition prototype for University Student Wellbeing Coordinators."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Lightweight in-memory per-IP sliding-window rate limiter."""
    path = request.url.path
    if path in _EXEMPT_PATHS or path.startswith("/assets/") or not path.startswith("/api/"):
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _RATE_BUCKETS[client_ip]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()

    if len(bucket) >= settings.rate_limit_requests_per_minute:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Rate limit exceeded. Please retry shortly."},
        )
    bucket.append(now)
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred."},
    )


app.include_router(api_router)

_FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
_FRONTEND_INDEX = _FRONTEND_DIST_DIR / "index.html"
_FRONTEND_ASSETS = _FRONTEND_DIST_DIR / "assets"

if _FRONTEND_INDEX.is_file():
    if _FRONTEND_ASSETS.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_FRONTEND_ASSETS)), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    def serve_frontend_root() -> FileResponse:
        return FileResponse(str(_FRONTEND_INDEX))

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend_spa(full_path: str) -> FileResponse:
        clean_path = full_path.lstrip("/")
        if clean_path == "api" or clean_path.startswith("api/") or clean_path in {"docs", "redoc", "openapi.json"}:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
        candidate = (_FRONTEND_DIST_DIR / clean_path).resolve()
        if (
            clean_path
            and candidate.is_file()
            and _FRONTEND_DIST_DIR.resolve() in candidate.parents
        ):
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_INDEX))
