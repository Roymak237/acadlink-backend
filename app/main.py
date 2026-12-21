import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import DEFAULT_JWT_SECRET, Settings, get_settings
from app.database import SessionLocal
from app.ratelimit import SlidingWindowRateLimiter
from app.routers import admin, announcements, auth, notes, reports, timetable
from app.uploads import cleanup_orphan_uploads

logger = logging.getLogger("acadlink")


def _sweep_orphans(settings: Settings) -> int:
    with SessionLocal() as db:
        removed = cleanup_orphan_uploads(
            db,
            settings.upload_path,
            min_age_seconds=settings.upload_orphan_grace_minutes * 60,
        )
    return len(removed)


async def _sweep_orphans_async(settings: Settings) -> None:
    removed = await asyncio.to_thread(_sweep_orphans, settings)
    if removed:
        logger.info("Removed %d orphan upload(s)", removed)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = get_settings()

    async def periodic_sweep() -> None:
        while True:
            try:
                await _sweep_orphans_async(settings)
            except Exception:
                logger.exception("Orphan upload sweep failed")
            await asyncio.sleep(max(60, settings.upload_cleanup_interval_minutes * 60))

    task = None
    if settings.upload_cleanup_interval_minutes > 0:
        task = asyncio.create_task(periodic_sweep())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.jwt_secret == DEFAULT_JWT_SECRET:
        logger.warning("JWT_SECRET is not set. Using an insecure development secret.")

    app = FastAPI(
        title="AcadLink API",
        version="1.0.0",
        description="Backend for the AcadLink student app: auth, timetable, notes, announcements and moderation.",
        lifespan=_lifespan,
    )
    app.state.rate_limiter = SlidingWindowRateLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for router in (auth.router, timetable.router, notes.router, announcements.router, reports.router, admin.router):
        app.include_router(router, prefix="/api")

    @app.get("/api/health", tags=["health"])
    @app.get("/health", tags=["health"], include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
