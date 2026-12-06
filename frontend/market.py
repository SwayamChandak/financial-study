"""NSE and BSE market data and shared watchlist endpoints."""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from functools import lru_cache
from http import HTTPStatus
from typing import Annotated, Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request as URLRequest
from urllib.request import urlopen

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from config.settings import settings
from frontend.market_analysis import (
    align,
    beta,
    candle_patterns,
    daily_returns,
    pearson,
    rebase,
    rsi,
    rsi_signals,
    sma,
    sma_crosses,
    support_resistance,
)
from infrastructure.database.connection import (
    create_database_engine,
    create_session_factory,
)
from infrastructure.database.models import WatchlistStock
from llm.routes import check_origin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/market", tags=["Market"])
SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9&_-]{0,27}\.(NS|BO)$")
INDEX_SYMBOLS = frozenset(
    {"^NSEI", "^BSESN", "^NSEBANK", "^CNXIT", "^CNXAUTO", "^CNXPHARMA", "^CNXFMCG"}
)
RANGES = {
    "1d": ("1d", "5m"),
    "5d": ("5d", "15m"),
    "1mo": ("1mo", "1d"),
    "6mo": ("6mo", "1d"),
    "1y": ("1y", "1d"),
    "2y": ("2y", "1d"),
    "5y": ("5y", "1d"),
}
DailyRange = Literal["1mo", "6mo", "1y", "2y", "5y"]
ANALYSIS_PERIOD: dict[str, str] = {
    "1mo": "1y",
    "6mo": "1y",
    "1y": "1y",
    "2y": "2y",
    "5y": "5y",
}
ANALYSIS_DAYS: dict[str, int] = {
    "1mo": 31,
    "6mo": 182,
    "1y": 365,
    "2y": 730,
    "5y": 1826,
}
MIN_ALIGNED_POINTS = 2
CHART_TTL_SECONDS = 300
CHART_STALE_SECONDS = 3600
CHART_CACHE_SIZE = 256
_upstream_slots = threading.BoundedSemaphore(4)
_cache_guard = threading.Lock()
_chart_cache: OrderedDict[tuple[str, str, str], tuple[float, dict[str, Any]]] = (
    OrderedDict()
)
_key_locks: dict[tuple[str, str, str], threading.Lock] = {}


@lru_cache(maxsize=1)
def session_factory() -> async_sessionmaker[AsyncSession]:
    return create_session_factory(create_database_engine(settings.database_url))


async def database_session() -> AsyncIterator[AsyncSession]:
    try:
        async with session_factory()() as session:
            yield session
    except (SQLAlchemyError, OSError):
        logger.exception("Watchlist database operation failed")
        raise HTTPException(503, "Watchlist database is unavailable.") from None


Session = Annotated[AsyncSession, Depends(database_session)]


def valid_symbol(symbol: str) -> str:
    symbol = symbol.strip().upper()
    if not SYMBOL.fullmatch(symbol):
        raise HTTPException(400, "Use an NSE (.NS) or BSE (.BO) stock symbol.")
    return symbol


def valid_market_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if normalized in INDEX_SYMBOLS or SYMBOL.fullmatch(normalized):
        return normalized
    raise HTTPException(
        400, "Use an NSE (.NS) or BSE (.BO) stock symbol or a supported index."
    )


def yahoo_json(path: str, params: dict[str, str]) -> dict[str, Any]:
    url = f"https://query1.finance.yahoo.com{path}?{urlencode(params)}"
    request = URLRequest(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with _upstream_slots, urlopen(request, timeout=10) as response:
            return TypeAdapter(dict[str, Any]).validate_python(json.load(response))
    except HTTPError as exc:
        logger.warning("Yahoo Finance request failed with status %s", exc.code)
        if exc.code == HTTPStatus.NOT_FOUND:
            raise HTTPException(404, "Stock data not found.") from None
        raise HTTPException(
            502, "Yahoo Finance is unavailable or rate-limiting requests."
        ) from None
    except (URLError, TimeoutError, ValueError, OSError):
        logger.warning("Yahoo Finance request failed", exc_info=True)
        raise HTTPException(
            502, "Could not retrieve data from Yahoo Finance."
        ) from None


@router.get("/search")
def search(
    q: Annotated[str, Query(min_length=1, max_length=80)],
) -> list[dict[str, str]]:
    data = yahoo_json(
        "/v1/finance/search", {"q": q, "quotesCount": "20", "newsCount": "0"}
    )
    try:
        quotes = TypeAdapter(list[dict[str, Any]]).validate_python(data.get("quotes"))
    except ValidationError:
        logger.warning("Yahoo Finance returned incomplete search data")
        raise HTTPException(
            502, "Yahoo Finance returned incomplete search data."
        ) from None
    results: list[dict[str, str]] = []
    for item in quotes:
        symbol = item.get("symbol")
        name = item.get("shortname") or item.get("longname") or symbol
        if (
            isinstance(symbol, str)
            and SYMBOL.fullmatch(symbol)
            and item.get("quoteType") == "EQUITY"
            and isinstance(name, str)
        ):
            results.append({"symbol": symbol, "name": name[:200]})
    return results


def number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def clear_market_cache() -> None:
    with _cache_guard:
        _chart_cache.clear()
        _key_locks.clear()


def _now() -> float:
    return time.monotonic()


def _has_chart_result(data: dict[str, Any]) -> bool:
    chart_data = data.get("chart")
    return isinstance(chart_data, dict) and bool(chart_data.get("result"))


def _cached_chart(key: tuple[str, str, str], max_age: float) -> dict[str, Any] | None:
    with _cache_guard:
        entry = _chart_cache.get(key)
        if entry is None or _now() - entry[0] > max_age:
            return None
        return entry[1]


def _store_chart(key: tuple[str, str, str], data: dict[str, Any]) -> None:
    with _cache_guard:
        _chart_cache[key] = (_now(), data)
        _chart_cache.move_to_end(key)
        while len(_chart_cache) > CHART_CACHE_SIZE:
            _chart_cache.popitem(last=False)


def _chart_key_lock(key: tuple[str, str, str]) -> threading.Lock:
    with _cache_guard:
        return _key_locks.setdefault(key, threading.Lock())


def chart_payload(symbol: str, period: str, interval: str) -> dict[str, Any]:
    key = (symbol, period, interval)
    fresh = _cached_chart(key, CHART_TTL_SECONDS)
    if fresh is not None:
        return fresh
    with _chart_key_lock(key):
        fresh = _cached_chart(key, CHART_TTL_SECONDS)
        if fresh is not None:
            return fresh
        try:
            data = yahoo_json(
                f"/v8/finance/chart/{quote(symbol)}",
                {"range": period, "interval": interval},
            )
        except HTTPException as exc:
            if exc.status_code == HTTPStatus.BAD_GATEWAY:
                stale = _cached_chart(key, CHART_STALE_SECONDS)
                if stale is not None:
                    logger.warning("Serving stale Yahoo data for %s", symbol)
                    return stale
            raise
        if _has_chart_result(data):
            _store_chart(key, data)
        return data


def fetch_chart(symbol: str, period: str, interval: str) -> dict[str, Any]:
    data = chart_payload(symbol, period, interval)
    try:
        result = data["chart"]["result"][0]
        meta = result["meta"]
        quote_data = result["indicators"]["quote"][0]
        timestamps = result.get("timestamp", [])
        price = meta["regularMarketPrice"]
        if not number(price):
            raise ValueError("Invalid price")
        candles: list[dict[str, Any]] = []
        for timestamp, open_, high, low, close, volume in zip(
            timestamps,
            quote_data["open"],
            quote_data["high"],
            quote_data["low"],
            quote_data["close"],
            quote_data["volume"],
            strict=True,
        ):
            if all(number(value) for value in (timestamp, open_, high, low, close)):
                candles.append(
                    {
                        "time": int(timestamp),
                        "open": open_,
                        "high": high,
                        "low": low,
                        "close": close,
                        "volume": volume if number(volume) else None,
                    }
                )
        if not candles:
            raise ValueError("No price history")
        market_time = meta.get("regularMarketTime")
        return {
            "symbol": symbol,
            "name": meta.get("shortName") or meta.get("longName") or symbol,
            "currency": meta.get("currency", "INR"),
            "price": price,
            "market_time": market_time if number(market_time) else None,
            "interval": interval,
            "candles": candles,
        }
    except (KeyError, IndexError, TypeError, ValueError):
        logger.warning("Yahoo Finance returned incomplete chart data for %s", symbol)
        raise HTTPException(
            502, "Yahoo Finance returned incomplete price data."
        ) from None


@router.get("/chart/{symbol}")
def chart(
    symbol: str,
    range: Literal["1d", "5d", "1mo", "6mo", "1y", "2y", "5y"] = "1d",
) -> dict[str, Any]:
    period, interval = RANGES[range]
    return fetch_chart(valid_market_symbol(symbol), period, interval)


def _window(candles: list[dict[str, Any]], days: int) -> list[dict[str, Any]]:
    cutoff = candles[-1]["time"] - days * 86400
    return [candle for candle in candles if candle["time"] >= cutoff]


def _series(
    times: list[int], values: list[float | None], cutoff: int
) -> list[dict[str, Any]]:
    return [
        {"time": time_, "value": value}
        for time_, value in zip(times, values, strict=True)
        if value is not None and time_ >= cutoff
    ]


def _sma_overlay(times: list[int], closes: list[float], cutoff: int) -> dict[str, Any]:
    return {
        "type": "sma",
        "periods": [20, 50],
        "series": {
            "20": _series(times, sma(closes, 20), cutoff),
            "50": _series(times, sma(closes, 50), cutoff),
        },
        "crosses": [
            cross
            for cross in sma_crosses(times, closes, 20, 50)
            if cross["time"] >= cutoff
        ],
    }


def _rsi_overlay(times: list[int], closes: list[float], cutoff: int) -> dict[str, Any]:
    values = rsi(closes, 14)
    return {
        "type": "rsi",
        "period": 14,
        "series": _series(times, values, cutoff),
        "signals": [
            signal for signal in rsi_signals(times, values) if signal["time"] >= cutoff
        ],
    }


@router.get("/study/{symbol}")
def study(
    symbol: str,
    indicator: Literal["sma", "rsi", "levels", "candles"],
    range: DailyRange = "1y",
) -> dict[str, Any]:
    symbol = valid_market_symbol(symbol)
    chart_data = fetch_chart(symbol, ANALYSIS_PERIOD[range], "1d")
    candles: list[dict[str, Any]] = chart_data["candles"]
    times = [candle["time"] for candle in candles]
    closes = [float(candle["close"]) for candle in candles]
    visible = _window(candles, ANALYSIS_DAYS[range])
    cutoff = visible[0]["time"]
    if indicator == "sma":
        overlay = _sma_overlay(times, closes, cutoff)
    elif indicator == "rsi":
        overlay = _rsi_overlay(times, closes, cutoff)
    elif indicator == "candles":
        overlay = {"type": "candles", "patterns": candle_patterns(visible)}
    else:
        overlay = {
            "type": "levels",
            "levels": support_resistance(visible),
        }
    return {
        "symbol": chart_data["symbol"],
        "name": chart_data["name"],
        "currency": chart_data["currency"],
        "interval": "1d",
        "candles": visible,
        "overlay": overlay,
    }


def _aligned_closes(
    stock_symbol: str, benchmark_symbol: str, range_: DailyRange
) -> tuple[list[int], list[float], list[float]]:
    period = ANALYSIS_PERIOD[range_]
    stock_candles = fetch_chart(stock_symbol, period, "1d")["candles"]
    benchmark_candles = fetch_chart(benchmark_symbol, period, "1d")["candles"]
    times, stock_closes, benchmark_closes = align(
        [(c["time"], float(c["close"])) for c in stock_candles],
        [(c["time"], float(c["close"])) for c in benchmark_candles],
    )
    if not times:
        raise HTTPException(404, "No overlapping price history for these symbols.")
    cutoff = times[-1] - ANALYSIS_DAYS[range_] * 86400
    keep = [index for index, time_ in enumerate(times) if time_ >= cutoff]
    if len(keep) < MIN_ALIGNED_POINTS:
        raise HTTPException(404, "No overlapping price history for these symbols.")
    return (
        [times[i] for i in keep],
        [stock_closes[i] for i in keep],
        [benchmark_closes[i] for i in keep],
    )


@router.get("/compare")
def compare(
    symbol: str,
    benchmark: str,
    range: DailyRange = "1y",
) -> dict[str, Any]:
    stock_symbol = valid_market_symbol(symbol)
    benchmark_symbol = valid_market_symbol(benchmark)
    if stock_symbol == benchmark_symbol:
        raise HTTPException(400, "Choose two different symbols to compare.")
    times, stock_closes, benchmark_closes = _aligned_closes(
        stock_symbol, benchmark_symbol, range
    )
    ratio = [s / b for s, b in zip(stock_closes, benchmark_closes, strict=True)]
    return {
        "symbol": stock_symbol,
        "benchmark_symbol": benchmark_symbol,
        "n": len(times),
        "time": times,
        "stock": rebase(stock_closes),
        "benchmark": rebase(benchmark_closes),
        "relative_strength": rebase(ratio),
        "beta": beta(daily_returns(stock_closes), daily_returns(benchmark_closes)),
    }


@router.get("/correlation")
def correlation(
    a: str,
    b: str,
    range: DailyRange = "1y",
) -> dict[str, Any]:
    first = valid_market_symbol(a)
    second = valid_market_symbol(b)
    if first == second:
        raise HTTPException(400, "Choose two different symbols to correlate.")
    times, first_closes, second_closes = _aligned_closes(first, second, range)
    returns_a = daily_returns(first_closes)
    returns_b = daily_returns(second_closes)
    return {
        "a": first,
        "b": second,
        "n": len(times),
        "pearson": pearson(returns_a, returns_b),
        "returns_a": returns_a,
        "returns_b": returns_b,
    }


class WatchlistInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.get("/watchlist")
async def list_watchlist(session: Session) -> list[dict[str, str]]:
    stocks = (
        await session.scalars(select(WatchlistStock).order_by(WatchlistStock.symbol))
    ).all()
    return [{"symbol": stock.symbol, "name": stock.name} for stock in stocks]


@router.put("/watchlist/{symbol}", status_code=204)
async def add_watchlist(
    symbol: str, body: WatchlistInput, request: Request, session: Session
) -> None:
    check_origin(request)
    symbol = valid_symbol(symbol)
    if await session.get(WatchlistStock, symbol) is None:
        session.add(WatchlistStock(symbol=symbol, name=body.name.strip()))
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            if await session.get(WatchlistStock, symbol) is None:
                raise


@router.delete("/watchlist/{symbol}", status_code=204)
async def remove_watchlist(symbol: str, request: Request, session: Session) -> None:
    check_origin(request)
    stock = await session.get(WatchlistStock, valid_symbol(symbol))
    if stock is not None:
        await session.delete(stock)
        await session.commit()
