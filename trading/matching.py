"""Pure rules for deciding when and at what price a pending order fills."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

PRICE_STEP = Decimal("0.01")
MONEY_STEP = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def price_of(value: float | Decimal | str) -> Decimal:
    """Round a market price to paise."""
    return Decimal(str(value)).quantize(PRICE_STEP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Candle:
    start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: float | None = None

    @classmethod
    def from_payload(cls, raw: dict[str, Any]) -> Candle:
        return cls(
            start=datetime.fromtimestamp(int(raw["time"]), UTC),
            open=price_of(raw["open"]),
            high=price_of(raw["high"]),
            low=price_of(raw["low"]),
            close=price_of(raw["close"]),
            volume=raw.get("volume"),
        )


@dataclass(frozen=True)
class Execution:
    price: Decimal
    at: datetime


@dataclass(frozen=True)
class Triggered:
    """A stop order whose trigger was hit but whose limit price was not reachable."""

    at: datetime


def limit_execution(
    side: str, limit: Decimal, candles: Sequence[Candle]
) -> Execution | None:
    """First candle where a resting limit order trades; gaps fill at the open."""
    for candle in candles:
        if side == "BUY" and candle.low <= limit:
            return Execution(min(limit, candle.open), candle.start)
        if side == "SELL" and candle.high >= limit:
            return Execution(max(limit, candle.open), candle.start)
    return None


def stop_execution(
    side: str,
    trigger: Decimal,
    limit: Decimal | None,
    candles: Sequence[Candle],
) -> Execution | Triggered | None:
    """Evaluate an SL (with *limit*) or SL-M (``limit=None``) order.

    A buy stop triggers when price rises to the trigger; a sell stop when it
    falls to it. An SL-M fills at the trigger, or at the open after a gap. An SL
    order fills the same way when that price respects its limit; otherwise it
    becomes a resting limit order from the next candle.
    """
    for index, candle in enumerate(candles):
        if side == "BUY" and candle.high >= trigger:
            price = max(trigger, candle.open)
            within_limit = limit is None or price <= limit
        elif side == "SELL" and candle.low <= trigger:
            price = min(trigger, candle.open)
            within_limit = limit is None or price >= limit
        else:
            continue
        if within_limit:
            return Execution(price, candle.start)
        assert limit is not None
        later = limit_execution(side, limit, candles[index + 1 :])
        return later or Triggered(candle.start)
    return None
