"""Market data and persistent watchlist behavior."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from frontend import market, server
from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory


@pytest.fixture
def client() -> Iterator[TestClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def create_tables() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    factory = create_session_factory(engine)

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    server.app.dependency_overrides[market.database_session] = session_override
    with TestClient(server.app) as http:
        yield http
    server.app.dependency_overrides.pop(market.database_session, None)
    asyncio.run(engine.dispose())


def test_watchlist_add_list_remove_and_cross_origin(client: TestClient) -> None:
    path = "/api/market/watchlist/RELIANCE.NS"
    assert client.put(path, json={"name": "Reliance"}).status_code == 204
    assert client.put(path, json={"name": "Reliance"}).status_code == 204
    assert client.get("/api/market/watchlist").json() == [
        {"symbol": "RELIANCE.NS", "name": "Reliance"}
    ]
    assert (
        client.delete(path, headers={"Origin": "https://example.com"}).status_code
        == 403
    )
    assert client.delete(path).status_code == 204
    assert client.get("/api/market/watchlist").json() == []
    assert (
        client.put("/api/market/watchlist/AAPL", json={"name": "Apple"}).status_code
        == 400
    )


def test_watchlist_reports_unavailable_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(market, "session_factory", Mock(side_effect=OSError("offline")))
    with TestClient(server.app) as http:
        response = http.get("/api/market/watchlist")
    assert response.status_code == 503
    assert response.json()["detail"] == "Watchlist database is unavailable."


def test_search_filters_to_indian_equities(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market,
        "yahoo_json",
        Mock(
            return_value={
                "quotes": [
                    {
                        "symbol": "RELIANCE.NS",
                        "shortname": "Reliance",
                        "quoteType": "EQUITY",
                    },
                    {
                        "symbol": "500325.BO",
                        "shortname": "Reliance BSE",
                        "quoteType": "EQUITY",
                    },
                    {"symbol": "AAPL", "shortname": "Apple", "quoteType": "EQUITY"},
                    {"symbol": "INDEX.NS", "shortname": "Index", "quoteType": "INDEX"},
                ]
            }
        ),
    )
    assert client.get("/api/market/search?q=rel").json() == [
        {"symbol": "RELIANCE.NS", "name": "Reliance"},
        {"symbol": "500325.BO", "name": "Reliance BSE"},
    ]


def test_chart_skips_missing_candles_and_validates_input(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market,
        "yahoo_json",
        Mock(
            return_value={
                "chart": {
                    "result": [
                        {
                            "meta": {
                                "regularMarketPrice": 102.5,
                                "regularMarketTime": 1700000000,
                                "currency": "INR",
                            },
                            "timestamp": [1700000000, 1700000300],
                            "indicators": {
                                "quote": [
                                    {
                                        "open": [100, None],
                                        "high": [103, None],
                                        "low": [99, None],
                                        "close": [102, None],
                                        "volume": [20, None],
                                    }
                                ]
                            },
                        }
                    ]
                }
            }
        ),
    )
    response = client.get("/api/market/chart/reliance.ns?range=1d")
    assert response.status_code == 200
    assert response.json()["price"] == 102.5
    assert response.json()["candles"] == [
        {
            "time": 1700000000,
            "open": 100,
            "high": 103,
            "low": 99,
            "close": 102,
            "volume": 20,
        }
    ]
    assert client.get("/api/market/chart/AAPL").status_code == 400
    assert client.get("/api/market/chart/RELIANCE.NS?range=10y").status_code == 422


def test_chart_surfaces_empty_provider_data(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market, "yahoo_json", Mock(return_value={"chart": {"result": None}})
    )
    assert client.get("/api/market/chart/RELIANCE.NS").status_code == 502
