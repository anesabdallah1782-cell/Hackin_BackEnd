import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.exceptions import register_exception_handlers
from app.services import gemini_service
from app.services.event_service import sync_event_statuses
from app.services.suggestion_service import media_root

logging.basicConfig(level=settings.LOG_LEVEL, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("app")


async def _event_status_loop(interval: int) -> None:
    """Periodically move events upcoming -> ongoing -> completed based on the clock."""
    while True:
        try:
            async with SessionLocal() as session:
                started, finished = await sync_event_statuses(session)
                if started or finished:
                    logger.info("Event status sync: %d started, %d completed", started, finished)
        except Exception:  # keep the loop alive; the next tick retries
            logger.exception("Event status sync failed")
        await asyncio.sleep(interval)


def _db_location() -> str:
    url = make_url(settings.DATABASE_URL)
    return f"{url.host}:{url.port or 5432}/{url.database}"


async def _check_database() -> None:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("Connected to PostgreSQL at %s", _db_location())
    except Exception as exc:  # the API still starts so /docs stays reachable
        logger.error(
            "Cannot connect to PostgreSQL at %s (%s). Start it with `docker compose up -d db`, "
            "check DATABASE_URL in .env, then run `alembic upgrade head`.",
            _db_location(),
            exc.__class__.__name__,
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await _check_database()
    if gemini_service.status() != "ready":
        logger.warning("GEMINI_API_KEY is not set: citizens' photo suggestions will be refused with 503")
    task = None
    if settings.EVENT_STATUS_SYNC_SECONDS > 0:
        task = asyncio.create_task(_event_status_loop(settings.EVENT_STATUS_SYNC_SECONDS))
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await gemini_service.close()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="1.0.0",
        description=(
            "Environmental volunteering platform for Algeria: tree planting (التشجير) and cleanup (التنظيف) "
            "campaigns with map discovery, capacity-safe registration, on-site attendance verification "
            "and national / wilaya leaderboards."
        ),
        lifespan=lifespan,
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials="*" not in settings.cors_origins_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    # Connection failures (PostgreSQL down / unreachable) -> clean 503 instead of a traceback.
    @app.exception_handler(OSError)
    @app.exception_handler(OperationalError)
    async def _database_unavailable(_: Request, exc: Exception) -> JSONResponse:
        logger.error("Database unavailable: %s", exc.__class__.__name__)
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "database_unavailable",
                    "message": f"Cannot reach the database at {_db_location()}",
                    "details": None,
                }
            },
        )

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    # Photos of citizens' suggestions (random file names).
    media_root().mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=media_root()), name="media")

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok", "model": gemini_service.status()}

    return app


app = create_app()
