"""The landing page at the root of the public app.

It reads neither Redis nor Postgres, so it answers with both of them unset.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.routing import Match

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi import FastAPI


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused:unused@db/unused")
    monkeypatch.setenv("REDIS_URL", "redis://unused:6379/1")
    monkeypatch.setenv("SESSION_SECRET_KEY", "test-secret")

    from gtfs_zone_rt_api.settings import get_settings

    get_settings.cache_clear()

    from gtfs_zone_rt_api.main import create_public_app

    yield create_public_app()
    get_settings.cache_clear()


def client_for(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_root_serves_the_landing_page(app: FastAPI) -> None:
    async with client_for(app) as client:
        response = await client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert "<h1>Live GTFS Realtime feeds</h1>" in response.text


async def test_root_answers_head_without_a_body(app: FastAPI) -> None:
    async with client_for(app) as client:
        response = await client.head("/")

    assert response.status_code == 200
    assert response.content == b""


async def test_every_local_link_matches_a_route(app: FastAPI) -> None:
    async with client_for(app) as client:
        html = (await client.get("/")).text

    paths = re.findall(r'href="(/[^"]*)"', html)
    assert "/feeds" in paths
    for path in paths:
        scope = {"type": "http", "method": "GET", "path": path, "headers": []}
        assert any(r.matches(scope)[0] is Match.FULL for r in app.routes), path


async def test_the_landing_page_is_not_in_the_schema(app: FastAPI) -> None:
    async with client_for(app) as client:
        schema = (await client.get("/openapi.json")).json()

    assert "/" not in schema["paths"]
    assert "/feeds" in schema["paths"]
