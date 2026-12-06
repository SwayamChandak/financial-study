"""Pure indicator and comparison math for daily market series."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

IST_OFFSET_SECONDS = 19800
SECONDS_PER_DAY = 86400
RSI_OVERBOUGHT = 70.0
RSI_OVERSOLD = 30.0
MIN_BETA_POINTS = 30
MIN_PEARSON_POINTS = 2
DOJI_BODY_RATIO = 0.1
SPINNING_TOP_BODY_RATIO = 0.3
MARUBOZU_BODY_RATIO = 0.9
MARUBOZU_WICK_RATIO = 0.05
HAMMER_WICK_TO_BODY = 2.0
LONG_BODY_RATIO = 0.5
STAR_BODY_RATIO = 0.3
TREND_LOOKBACK = 5
_ZERO_VARIANCE = 1e-18


def session_date(timestamp: int) -> int:
    return (timestamp + IST_OFFSET_SECONDS) // SECONDS_PER_DAY


def sma(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    for i in range(period - 1, len(values)):
        out[i] = sum(values[i - period + 1 : i + 1]) / period
    return out


def sma_crosses(
    times: Sequence[int],
    closes: Sequence[float],
    fast: int = 20,
    slow: int = 50,
) -> list[dict[str, Any]]:
    fast_values = sma(closes, fast)
    slow_values = sma(closes, slow)
    crosses: list[dict[str, Any]] = []
    for i in range(1, len(closes)):
        prev_fast, prev_slow = fast_values[i - 1], slow_values[i - 1]
        cur_fast, cur_slow = fast_values[i], slow_values[i]
        if None in (prev_fast, prev_slow, cur_fast, cur_slow):
            continue
        if prev_fast <= prev_slow and cur_fast > cur_slow:
            kind = "golden"
        elif prev_fast >= prev_slow and cur_fast < cur_slow:
            kind = "death"
        else:
            continue
        crosses.append({"time": times[i], "kind": kind, "value": closes[i]})
    return crosses


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out[period] = _rsi_value(avg_gain, avg_loss)
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i + 1] = _rsi_value(avg_gain, avg_loss)
    return out


def rsi_signals(
    times: Sequence[int], values: Sequence[float | None]
) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []
    for i in range(1, len(values)):
        prev, cur = values[i - 1], values[i]
        if prev is None or cur is None:
            continue
        if prev <= RSI_OVERBOUGHT < cur:
            kind = "overbought"
        elif prev >= RSI_OVERSOLD > cur:
            kind = "oversold"
        else:
            continue
        signals.append({"time": times[i], "kind": kind, "value": cur})
    return signals


def support_resistance(
    candles: Sequence[Mapping[str, Any]],
    lookback: int = 3,
    tolerance: float = 0.01,
    min_touches: int = 2,
) -> list[dict[str, Any]]:
    if len(candles) < 2 * lookback + 1:
        return []
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]
    pivots: list[float] = []
    for i in range(lookback, len(candles) - lookback):
        if highs[i] == max(highs[i - lookback : i + lookback + 1]):
            pivots.append(highs[i])
        if lows[i] == min(lows[i - lookback : i + lookback + 1]):
            pivots.append(lows[i])

    clusters: list[list[float]] = []
    for price in sorted(pivots):
        if clusters and price - clusters[-1][0] <= tolerance * clusters[-1][0]:
            clusters[-1].append(price)
        else:
            clusters.append([price])

    last_close = float(candles[-1]["close"])
    levels: list[dict[str, Any]] = []
    for members in clusters:
        if len(members) < min_touches:
            continue
        price = sum(members) / len(members)
        levels.append(
            {
                "price": round(price, 2),
                "kind": "support" if price < last_close else "resistance",
                "touches": len(members),
            }
        )
    return levels


def _trend(closes: Sequence[float], index: int) -> str | None:
    if index < TREND_LOOKBACK:
        return None
    if closes[index] > closes[index - TREND_LOOKBACK]:
        return "up"
    if closes[index] < closes[index - TREND_LOOKBACK]:
        return "down"
    return None


def _single_candle(
    open_: float, high: float, low: float, close: float, trend: str | None
) -> str | None:
    span = high - low
    if span <= 0:
        return None
    body = abs(close - open_)
    upper = high - max(open_, close)
    lower = min(open_, close) - low
    if (
        body >= MARUBOZU_BODY_RATIO * span
        and upper <= MARUBOZU_WICK_RATIO * span
        and lower <= MARUBOZU_WICK_RATIO * span
    ):
        return "bullish_marubozu" if close > open_ else "bearish_marubozu"
    if body <= DOJI_BODY_RATIO * span:
        return "doji"
    if body <= SPINNING_TOP_BODY_RATIO * span and upper > body and lower > body:
        return "spinning_top"
    if lower >= HAMMER_WICK_TO_BODY * body and upper <= body:
        if trend == "down":
            return "hammer"
        if trend == "up":
            return "hanging_man"
    if upper >= HAMMER_WICK_TO_BODY * body and lower <= body and trend == "up":
        return "shooting_star"
    return None


def _two_candle(
    first: tuple[float, float], second: tuple[float, float], trend: str | None
) -> str | None:
    o1, c1 = first
    o2, c2 = second
    body1 = abs(c1 - o1)
    body2 = abs(c2 - o2)
    midpoint = (o1 + c1) / 2
    if trend == "down" and c1 < o1 and c2 > o2:
        if o2 <= c1 and c2 >= o1:
            return "bullish_engulfing"
        if o2 < c1 and midpoint < c2 < o1:
            return "piercing"
        if body2 < body1 and max(o2, c2) <= max(o1, c1) and min(o2, c2) >= min(o1, c1):
            return "bullish_harami"
    if trend == "up" and c1 > o1 and c2 < o2:
        if o2 >= c1 and c2 <= o1:
            return "bearish_engulfing"
        if o2 > c1 and o1 < c2 < midpoint:
            return "dark_cloud_cover"
        if body2 < body1 and max(o2, c2) <= max(o1, c1) and min(o2, c2) >= min(o1, c1):
            return "bearish_harami"
    return None


def _three_candle(
    first: tuple[float, float, float, float],
    middle: tuple[float, float, float, float],
    last: tuple[float, float],
    trend: str | None,
) -> str | None:
    o1, h1, l1, c1 = first
    o2, h2, l2, c2 = middle
    o3, c3 = last
    span1 = h1 - l1
    if span1 <= 0 or abs(c1 - o1) < LONG_BODY_RATIO * span1:
        return None
    midpoint = (o1 + c1) / 2
    small_middle = abs(c2 - o2) <= STAR_BODY_RATIO * (h2 - l2)
    if trend == "down" and c1 < o1 and small_middle and max(o2, c2) < c1 and c3 > o3 and c3 > midpoint:
        return "morning_star"
    if trend == "up" and c1 > o1 and small_middle and min(o2, c2) > c1 and c3 < o3 and c3 < midpoint:
        return "evening_star"
    return None


def candle_patterns(
    candles: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    times = [candle["time"] for candle in candles]
    opens = [float(candle["open"]) for candle in candles]
    highs = [float(candle["high"]) for candle in candles]
    lows = [float(candle["low"]) for candle in candles]
    closes = [float(candle["close"]) for candle in candles]
    patterns: list[dict[str, Any]] = []
    for i in range(len(candles)):
        kind: str | None = None
        if i >= 2:
            kind = _three_candle(
                (opens[i - 2], highs[i - 2], lows[i - 2], closes[i - 2]),
                (opens[i - 1], highs[i - 1], lows[i - 1], closes[i - 1]),
                (opens[i], closes[i]),
                _trend(closes, i - 2),
            )
        if kind is None and i >= 1:
            kind = _two_candle(
                (opens[i - 1], closes[i - 1]),
                (opens[i], closes[i]),
                _trend(closes, i - 1),
            )
        if kind is None:
            kind = _single_candle(opens[i], highs[i], lows[i], closes[i], _trend(closes, i))
        if kind is not None:
            patterns.append({"time": times[i], "kind": kind, "price": closes[i]})
    return patterns


def align(
    a: Sequence[tuple[int, float]], b: Sequence[tuple[int, float]]
) -> tuple[list[int], list[float], list[float]]:
    b_by_day = {session_date(t): v for t, v in b}
    times: list[int] = []
    a_values: list[float] = []
    b_values: list[float] = []
    for t, value in a:
        other = b_by_day.get(session_date(t))
        if other is None:
            continue
        times.append(t)
        a_values.append(value)
        b_values.append(other)
    return times, a_values, b_values


def rebase(values: Sequence[float], base: float = 100.0) -> list[float]:
    first = values[0]
    return [value / first * base for value in values]


def daily_returns(values: Sequence[float]) -> list[float]:
    return [cur / prev - 1 for prev, cur in pairwise(values)]


def pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    n = len(x)
    if n < MIN_PEARSON_POINTS or n != len(y):
        return None
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    sxx = sum((a - mean_x) ** 2 for a in x)
    syy = sum((b - mean_y) ** 2 for b in y)
    if sxx < _ZERO_VARIANCE or syy < _ZERO_VARIANCE:
        return None
    sxy = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y, strict=True))
    return max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))


def beta(
    stock_returns: Sequence[float], benchmark_returns: Sequence[float]
) -> float | None:
    n = len(stock_returns)
    if n < MIN_BETA_POINTS or n != len(benchmark_returns):
        return None
    mean_s = sum(stock_returns) / n
    mean_b = sum(benchmark_returns) / n
    var_b = sum((b - mean_b) ** 2 for b in benchmark_returns)
    if var_b < _ZERO_VARIANCE:
        return None
    cov = sum(
        (s - mean_s) * (b - mean_b)
        for s, b in zip(stock_returns, benchmark_returns, strict=True)
    )
    return cov / var_b
