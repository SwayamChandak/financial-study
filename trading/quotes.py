"""Delayed prices and candles for trading, reusing the market data cache."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from frontend.market import fetch_chart
from trading.clock import ist_date
from trading.matching import Candle, price_of


@dataclass(frozen=True)
class Quote:
    symbol: str
    name: str
    price: Decimal
    market_time: datetime | None


@dataclass(frozen=True)
class Candles:
    name: str
    interval: str
    items: list[Candle]

    @property
    def daily(self) -> bool:
        return self.interval == "1d"


async def get_quote(symbol: str) -> Quote:
    """Latest delayed price; may be up to the market cache age behind."""
    data = await asyncio.to_thread(fetch_chart, symbol, "1d", "5m")
    market_time = data["market_time"]
    return Quote(
        symbol=symbol,
        name=str(data["name"]),
        price=price_of(data["price"]),
        market_time=(
            datetime.fromtimestamp(int(market_time), UTC) if market_time else None
        ),
    )


def _range_for(since: datetime, now: datetime) -> tuple[str, str]:
    days = (ist_date(now) - ist_date(since)).days
    if days == 0:
        return "1d", "5m"
    if days <= 4:
        return "5d", "15m"
    if days <= 28:
        return "1mo", "1d"
    return "6mo", "1d"


async def get_candles(symbol: str, since: datetime, now: datetime) -> Candles:
    """Candles covering ``since`` to now, as fine-grained as the data allows."""
    period, interval = _range_for(since, now)
    data = await asyncio.to_thread(fetch_chart, symbol, period, interval)
    return Candles(
        name=str(data["name"]),
        interval=str(data["interval"]),
        items=[Candle.from_payload(raw) for raw in data["candles"]],
    )


async def get_daily_candles(symbol: str) -> list[dict[str, Any]]:
    """A year of daily candles, as raw dictionaries for indicator maths."""
    data = await asyncio.to_thread(fetch_chart, symbol, "1y", "1d")
    return list(data["candles"])
