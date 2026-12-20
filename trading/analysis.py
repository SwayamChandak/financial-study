"""Deterministic facts about a closed trade and the chart it was taken on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from frontend.market_analysis import rsi, sma, support_resistance
from trading.clock import ist_date

NEAR_LEVEL = 0.015
MIN_HISTORY = 20
LEVEL_LOOKBACK = 120
OVERBOUGHT = 70
OVERSOLD = 30
THIN_VOLUME = 0.7
MIN_REWARD_TO_RISK = 1.0
SHORT_HOLD_SECONDS = 15 * 60


def entry_context(
    candles: Sequence[dict[str, Any]], entry: datetime
) -> dict[str, Any]:
    """Trend, RSI, nearby levels, and volume on the day a position was opened."""
    day = ist_date(entry)
    history = [
        candle
        for candle in candles
        if ist_date(datetime.fromtimestamp(int(candle["time"]), UTC)) <= day
    ]
    empty: dict[str, Any] = {
        "trend": None,
        "rsi": None,
        "near_support": None,
        "near_resistance": None,
        "volume_vs_avg": None,
    }
    if len(history) < MIN_HISTORY:
        return empty

    closes = [float(candle["close"]) for candle in history]
    last = closes[-1]
    fast = sma(closes, 20)[-1]
    slow = sma(closes, 50)[-1]
    if fast is None:
        return empty
    if slow is not None:
        trend = (
            "uptrend"
            if last > fast > slow
            else "downtrend"
            if last < fast < slow
            else "sideways"
        )
    else:
        trend = (
            "uptrend"
            if last > fast * 1.01
            else "downtrend"
            if last < fast * 0.99
            else "sideways"
        )

    levels = support_resistance(history[-LEVEL_LOOKBACK:])
    near_support = any(
        level["kind"] == "support" and 0 <= (last - level["price"]) / last <= NEAR_LEVEL
        for level in levels
    )
    near_resistance = any(
        level["kind"] == "resistance"
        and 0 <= (level["price"] - last) / last <= NEAR_LEVEL
        for level in levels
    )
    volumes = [
        float(candle["volume"])
        for candle in history[-(MIN_HISTORY + 1) : -1]
        if candle.get("volume")
    ]
    today = history[-1].get("volume")
    volume_vs_avg = (
        round(float(today) / (sum(volumes) / len(volumes)), 2)
        if volumes and today
        else None
    )
    value = rsi(closes, 14)[-1]
    return {
        "trend": trend,
        "rsi": None if value is None else round(value, 1),
        "near_support": near_support,
        "near_resistance": near_resistance,
        "volume_vs_avg": volume_vs_avg,
    }


@dataclass(frozen=True)
class Tag:
    """A noteworthy aspect of a trade and what to look up about it in the course."""

    key: str
    fact: str
    query: str


def tags_for(facts: dict[str, Any]) -> list[Tag]:
    """Turn trade facts into the course topics worth retrieving."""
    long = facts["direction"] == "LONG"
    tags: list[Tag] = []

    def add(key: str, fact: str, query: str) -> None:
        tags.append(Tag(key, fact, query))

    if not facts["stop_loss_set"]:
        add(
            "no_stop_loss",
            "No stop-loss was set or placed for this trade.",
            "stop-loss to limit the loss on a trade and where to place it",
        )
    reward = facts.get("reward_to_risk")
    if facts["stop_loss_set"] and facts["target_set"] and reward is not None:
        if reward < MIN_REWARD_TO_RISK:
            add(
                "poor_reward_to_risk",
                f"The plan risked more than it aimed to gain (reward to risk {reward}).",
                "reward to risk ratio minimum acceptable trade",
            )
    elif facts["stop_loss_set"] and not facts["target_set"]:
        add(
            "no_target",
            "A stop-loss was set but no profit target.",
            "reward to risk ratio and setting a target",
        )
    trend = facts.get("trend")
    if (long and trend == "downtrend") or (not long and trend == "uptrend"):
        add(
            "against_trend",
            f"The {'buy' if long else 'short'} was taken while the chart was in a "
            f"{trend}.",
            "trading with the prevailing trend and the prior trend before candlestick patterns",
        )
    if long and facts.get("near_resistance"):
        add(
            "near_resistance",
            "The entry was close to a resistance level.",
            "resistance level price struggles to rise above and what to expect",
        )
    if not long and facts.get("near_support"):
        add(
            "near_support",
            "The short was taken close to a support level.",
            "support level price finds buyers and bounces",
        )
    rsi_value = facts.get("rsi")
    if rsi_value is not None and long and rsi_value >= OVERBOUGHT:
        add(
            "overbought_entry",
            f"The buy came with RSI at {rsi_value} (overbought).",
            "relative strength index overbought above 70",
        )
    if rsi_value is not None and not long and rsi_value <= OVERSOLD:
        add(
            "oversold_short",
            f"The short came with RSI at {rsi_value} (oversold).",
            "relative strength index oversold below 30",
        )
    volume = facts.get("volume_vs_avg")
    if volume is not None and volume < THIN_VOLUME:
        add(
            "thin_volume",
            f"Entry-day volume was only {volume}x the 20-day average.",
            "volume confirms price moves and low volume days",
        )
    if not long:
        add(
            "short_selling",
            "This was a short sale.",
            "short selling going short sell first buy later",
        )
    if facts["product"] == "MIS":
        add(
            "intraday",
            "This was an intraday (MIS) trade.",
            "intraday trading square off and the risks of day trading",
        )
    if facts.get("exited_by_stop"):
        add(
            "stop_hit",
            "The trade ended when a stop-loss order triggered.",
            "stop-loss order trigger price and execution",
        )
    if facts.get("entered_after_hours"):
        add(
            "after_hours_fill",
            "The entry order was filled at the last close, outside market hours.",
            "market order versus limit order and order execution price",
        )
    if facts["pnl"] < 0 and facts["held_seconds"] < SHORT_HOLD_SECONDS:
        add(
            "quick_loss",
            "The position was closed at a loss within minutes.",
            "scalping and the discipline of cutting losses",
        )
    if not tags:
        add(
            "good_process",
            "No process problems were detected.",
            "checklist for taking a trade with candlestick patterns and risk",
        )
    return tags
