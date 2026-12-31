from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from sqlalchemy import text

from gtfs_zone_rt_api.database import get_engine, get_session_factory
from gtfs_zone_rt_api.routers.catalog import router as catalog_router
from gtfs_zone_rt_api.routers.gtfs_rt import router as gtfs_rt_router
from gtfs_zone_rt_api.routers.ingest import router as ingest_router
from gtfs_zone_rt_api.routers.internal import router as internal_router
from gtfs_zone_rt_api.routers.static_feed import router as static_feed_router
from gtfs_zone_rt_api.settings import get_settings

LANDING_PAGE = Path(__file__).with_name("landing.html")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = get_settings()
    # Verify Redis connectivity on startup
    redis = aioredis.from_url(str(settings.redis_url))
    await redis.ping()
    app.state.redis = redis

    yield

    await redis.aclose()
    await get_engine().dispose()


def create_public_app() -> FastAPI:
    settings = get_settings()
    include_in_schema = settings.debug

    app = FastAPI(
        title="gtfs.zone GTFS Realtime API",
        description=(
            "Live GTFS Realtime vehicle positions, trip updates and service alerts "
            "as protobuf or JSON."
        ),
        lifespan=lifespan,
    )

    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_methods=["GET"],
            allow_headers=["*"],
        )

    app.include_router(gtfs_rt_router)
    # Beside the `.pb` routes and matched the same way: every path here is a
    # literal filename under `/{feed_name}/`, so nothing is a catch-all and the
    # include order between them does not matter.
    app.include_router(static_feed_router)
    # In the schema unconditionally, unlike the two below: this one is public
    # API that another site consumes, so its shape is worth publishing.
    app.include_router(catalog_router)
    app.include_router(ingest_router, include_in_schema=include_in_schema)
    app.include_router(internal_router, include_in_schema=include_in_schema)

    landing_html = LANDING_PAGE.read_text(encoding="utf-8")

    @app.api_route(
        "/",
        methods=["GET", "HEAD"],
        response_class=HTMLResponse,
        include_in_schema=False,
    )
    async def landing() -> str:
        return landing_html

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        redis: aioredis.Redis = request.app.state.redis
        await redis.ping()
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_public_app()
