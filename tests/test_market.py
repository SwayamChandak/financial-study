"""Market data and persistent watchlist behavior."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import Mock
from urllib.parse import unquote

import pytest
from conftest import UserSwitch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from frontend import market, server
from infrastructure.database import session as database
from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory
from infrastructure.database.session import database_session

START = 1_700_000_000
DAY = 86400


@pytest.fixture(autouse=True)
def reset_market_cache() -> Iterator[None]:
    market.clear_market_cache()
    yield
    market.clear_market_cache()


def _payload(closes: list[float], name: str) -> dict[str, Any]:
    timestamps = [START + i * DAY for i in range(len(closes))]
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": closes[-1],
                        "regularMarketTime": timestamps[-1],
                        "currency": "INR",
                        "shortName": name,
                    },
                    "timestamp": timestamps,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": [value + 1 for value in closes],
                                "low": [value - 1 for value in closes],
                                "close": closes,
                                "volume": [1000] * len(closes),
                            }
                        ]
                    },
                }
            ]
        }
    }


def _series(seed: float, step: float, length: int = 300) -> list[float]:
    return [seed + step * i + ((i * 7) % 11) for i in range(length)]


def _yahoo(series: dict[str, list[float]]) -> Mock:
    def respond(path: str, params: dict[str, str]) -> dict[str, Any]:
        symbol = unquote(path.rsplit("/", 1)[-1])
        return _payload(series[symbol], symbol)

    return Mock(side_effect=respond)


MARKET = {
    "RELIANCE.NS": _series(2400, 0.9),
    "^NSEI": _series(24000, 9.0),
}


@pytest.fixture
def client(signed_in: UserSwitch) -> Iterator[TestClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def create_tables() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    factory = create_session_factory(engine)

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    server.app.dependency_overrides[database_session] = session_override
    with TestClient(server.app) as http:
        yield http
    server.app.dependency_overrides.pop(database_session, None)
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
    monkeypatch: pytest.MonkeyPatch, signed_in: UserSwitch,
) -> None:
    server.app.dependency_overrides.pop(database_session, None)
    monkeypatch.setattr(database, "session_factory", Mock(side_effect=OSError("offline")))
    with TestClient(server.app) as http:
        response = http.get("/api/market/watchlist")
    assert response.status_code == 503
    assert response.json()["detail"] == "The database is unavailable."


def test_watchlists_are_private_to_each_learner(
    client: TestClient, signed_in: UserSwitch,
) -> None:
    path = "/api/market/watchlist/RELIANCE.NS"
    assert client.put(path, json={"name": "Reliance"}).status_code == 204

    signed_in.user = signed_in.other
    assert client.get("/api/market/watchlist").json() == []
    assert client.put(path, json={"name": "Reliance Industries"}).status_code == 204
    assert client.delete(path).status_code == 204

    signed_in.user = signed_in.primary
    assert client.get("/api/market/watchlist").json() == [
        {"symbol": "RELIANCE.NS", "name": "Reliance"}
    ]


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


def test_chart_accepts_index_symbols_and_longer_ranges(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market, "yahoo_json", _yahoo(MARKET))
    response = client.get("/api/market/chart/%5ENSEI?range=5y")
    assert response.status_code == 200
    assert response.json()["symbol"] == "^NSEI"
    assert client.get("/api/market/chart/RELIANCE.NS?range=10y").status_code == 422


def test_watchlist_still_rejects_index_symbols(client: TestClient) -> None:
    response = client.put("/api/market/watchlist/%5ENSEI", json={"name": "Nifty"})
    assert response.status_code == 400


def test_study_sma_overlay_is_sliced_to_range(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market, "yahoo_json", _yahoo(MARKET))
    body = client.get("/api/market/study/RELIANCE.NS?indicator=sma&range=1mo").json()
    last = body["candles"][-1]["time"]
    assert body["interval"] == "1d"
    assert all(candle["time"] >= last - 31 * DAY for candle in body["candles"])
    overlay = body["overlay"]
    assert overlay["type"] == "sma"
    assert overlay["periods"] == [20, 50]
    assert set(overlay["series"]) == {"20", "50"}
    assert all(point["time"] >= last - 31 * DAY for point in overlay["series"]["20"])
    assert all(
        {"time", "kind", "value"} == set(cross) for cross in overlay["crosses"]
    )


def test_study_rsi_and_levels_overlays_have_expected_shape(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market, "yahoo_json", _yahoo(MARKET))
    rsi_body = client.get("/api/market/study/RELIANCE.NS?indicator=rsi&range=1y").json()
    assert rsi_body["overlay"]["type"] == "rsi"
    assert rsi_body["overlay"]["period"] == 14
    values = [point["value"] for point in rsi_body["overlay"]["series"]]
    assert values and all(0 <= value <= 100 for value in values)
    assert all(
        signal["kind"] in {"overbought", "oversold"}
        for signal in rsi_body["overlay"]["signals"]
    )

    levels_body = client.get(
        "/api/market/study/RELIANCE.NS?indicator=levels&range=1y"
    ).json()
    assert levels_body["overlay"]["type"] == "levels"
    for level in levels_body["overlay"]["levels"]:
        assert level["kind"] in {"support", "resistance"}
        assert level["touches"] >= 2


def test_study_candles_overlay_lists_doji_and_spinning_top_markers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market, "yahoo_json", _yahoo(MARKET))
    body = client.get("/api/market/study/RELIANCE.NS?indicator=candles&range=1y").json()
    assert body["overlay"]["type"] == "candles"
    assert all(
        pattern["kind"] in {"doji", "spinning_top"}
        for pattern in body["overlay"]["patterns"]
    )


def test_study_rejects_unknown_indicator_and_range(client: TestClient) -> None:
    assert client.get("/api/market/study/RELIANCE.NS?indicator=macd").status_code == 422
    assert (
        client.get("/api/market/study/RELIANCE.NS?indicator=sma&range=10y").status_code
        == 422
    )


def test_compare_rebases_both_series_and_rejects_same_symbol(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market, "yahoo_json", _yahoo(MARKET))
    body = client.get("/api/market/compare?symbol=RELIANCE.NS&benchmark=%5ENSEI").json()
    assert body["symbol"] == "RELIANCE.NS"
    assert body["benchmark_symbol"] == "^NSEI"
    assert body["n"] == len(body["time"]) == len(body["stock"])
    assert body["stock"][0] == pytest.approx(100)
    assert body["benchmark"][0] == pytest.approx(100)
    assert body["relative_strength"][0] == pytest.approx(100)
    assert isinstance(body["beta"], float)
    assert (
        client.get("/api/market/compare?symbol=RELIANCE.NS&benchmark=RELIANCE.NS").status_code
        == 400
    )
    assert (
        client.get("/api/market/compare?symbol=AAPL&benchmark=%5ENSEI").status_code
        == 400
    )


def test_correlation_of_proportional_series_is_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _series(100, 0.5)
    monkeypatch.setattr(
        market,
        "yahoo_json",
        _yahoo({"RELIANCE.NS": base, "TCS.NS": [2 * value for value in base]}),
    )
    body = client.get("/api/market/correlation?a=RELIANCE.NS&b=TCS.NS&range=1y").json()
    assert body["a"] == "RELIANCE.NS"
    assert body["b"] == "TCS.NS"
    assert body["pearson"] == pytest.approx(1.0)
    assert len(body["returns_a"]) == len(body["returns_b"]) == body["n"] - 1


def test_chart_responses_are_cached_and_shared_across_endpoints(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = _yahoo(MARKET)
    monkeypatch.setattr(market, "yahoo_json", upstream)
    client.get("/api/market/chart/RELIANCE.NS?range=1y")
    client.get("/api/market/study/RELIANCE.NS?indicator=sma&range=1y")
    assert upstream.call_count == 1
    client.get("/api/market/compare?symbol=RELIANCE.NS&benchmark=%5ENSEI")
    assert upstream.call_count == 2


def test_stale_cache_is_served_only_within_an_hour(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = {"now": 0.0}
    monkeypatch.setattr(market, "_now", lambda: clock["now"])
    upstream = Mock(
        side_effect=[
            _payload(MARKET["RELIANCE.NS"], "Reliance"),
            HTTPException(502, "down"),
            HTTPException(502, "down"),
        ]
    )
    monkeypatch.setattr(market, "yahoo_json", upstream)
    path = "/api/market/chart/RELIANCE.NS?range=1y"
    assert client.get(path).status_code == 200
    clock["now"] = 400.0
    assert client.get(path).status_code == 200
    clock["now"] = 4000.0
    assert client.get(path).status_code == 502
