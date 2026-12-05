"""NSE and BSE market data and shared watchlist endpoints."""

from __future__ import annotations

import json
import logging
import math
import re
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
from infrastructure.database.connection import (
    create_database_engine,
    create_session_factory,
)
from infrastructure.database.models import WatchlistStock
from llm.routes import check_origin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/market", tags=["Market"])
SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9&_-]{0,27}\.(NS|BO)$")
RANGES = {
    "1d": ("1d", "5m"),
    "5d": ("5d", "15m"),
    "1mo": ("1mo", "1d"),
    "6mo": ("6mo", "1d"),
    "1y": ("1y", "1d"),
}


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


def yahoo_json(path: str, params: dict[str, str]) -> dict[str, Any]:
    url = f"https://query1.finance.yahoo.com{path}?{urlencode(params)}"
    request = URLRequest(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(request, timeout=10) as response:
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


@router.get("/chart/{symbol}")
def chart(
    symbol: str, range: Literal["1d", "5d", "1mo", "6mo", "1y"] = "1d"
) -> dict[str, Any]:
    symbol = valid_symbol(symbol)
    period, interval = RANGES[range]
    data = yahoo_json(
        f"/v8/finance/chart/{quote(symbol)}", {"range": period, "interval": interval}
    )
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
