import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import DEFAULT_JWT_SECRET, get_settings
from app.routers import admin, announcements, auth, notes, reports, timetable

logger = logging.getLogger("acadlink")


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.jwt_secret == DEFAULT_JWT_SECRET:
        logger.warning("JWT_SECRET is not set. Using an insecure development secret.")

    app = FastAPI(
        title="AcadLink API",
        version="1.0.0",
        description="Backend for the AcadLink student app: auth, timetable, notes, announcements and moderation.",
    )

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
