"""Order matching rules, unlock table, and market clock."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from trading.clock import before_square_off, market_open
from trading.matching import (
    Candle,
    Execution,
    Triggered,
    limit_execution,
    stop_execution,
)
from trading.unlocks import capabilities, is_unlocked, require_feature

T0 = datetime(2026, 3, 2, 5, 0, tzinfo=UTC)


def candle(minute: int, open_: str, high: str, low: str, close: str) -> Candle:
    return Candle(
        T0 + timedelta(minutes=5 * minute),
        Decimal(open_),
        Decimal(high),
        Decimal(low),
        Decimal(close),
    )


def test_buy_limit_fills_at_the_limit_or_a_better_gap_open() -> None:
    inside = [candle(0, "101", "102", "99", "100"), candle(1, "100", "100", "94", "95")]
    gap_down = [candle(0, "90", "92", "88", "91")]

    assert limit_execution("BUY", Decimal(95), inside) == Execution(
        Decimal(95), inside[1].start
    )
    assert limit_execution("BUY", Decimal(95), gap_down) == Execution(
        Decimal(90), gap_down[0].start
    )
    assert limit_execution("BUY", Decimal(80), inside) is None


def test_sell_limit_fills_at_the_limit_or_a_better_gap_open() -> None:
    inside = [candle(0, "100", "104", "99", "103")]
    gap_up = [candle(0, "110", "112", "109", "111")]

    assert limit_execution("SELL", Decimal(103), inside) == Execution(
        Decimal(103), inside[0].start
    )
    assert limit_execution("SELL", Decimal(105), gap_up) == Execution(
        Decimal(110), gap_up[0].start
    )
    assert limit_execution("SELL", Decimal(120), gap_up) is None


def test_sell_stop_market_triggers_when_price_falls_to_the_trigger() -> None:
    candles = [candle(0, "100", "101", "97", "98"), candle(1, "98", "98", "94", "95")]

    assert stop_execution("SELL", Decimal(95), None, candles) == Execution(
        Decimal(95), candles[1].start
    )


def test_stop_market_after_a_gap_fills_at_the_open() -> None:
    sell = [candle(0, "90", "92", "88", "89")]
    buy = [candle(0, "112", "115", "111", "114")]

    assert stop_execution("SELL", Decimal(95), None, sell) == Execution(
        Decimal(90), sell[0].start
    )
    assert stop_execution("BUY", Decimal(105), None, buy) == Execution(
        Decimal(112), buy[0].start
    )


def test_stop_limit_becomes_a_resting_limit_when_a_gap_skips_it() -> None:
    gap = candle(0, "90", "91", "88", "89")
    recovery = candle(1, "90", "95", "89", "94")

    first = stop_execution("SELL", Decimal(95), Decimal(94), [gap])
    assert first == Triggered(gap.start)

    later = stop_execution("SELL", Decimal(95), Decimal(94), [gap, recovery])
    assert later == Execution(Decimal(94), recovery.start)


def test_untouched_stops_do_not_trigger() -> None:
    candles = [candle(0, "100", "103", "99", "102")]

    assert stop_execution("SELL", Decimal(95), None, candles) is None
    assert stop_execution("BUY", Decimal(110), Decimal(111), candles) is None


@pytest.mark.parametrize(
    ("completed", "feature", "expected"),
    [
        ([], "delivery_orders", False),
        ([(1, 5)], "delivery_orders", False),
        ([(1, 6)], "delivery_orders", True),
        ([(1, 6)], "advanced_orders", False),
        ([(1, 9)], "benchmark", True),
        ([(1, 9)], "intraday_short", True),
        ([(1, 14)], "target_rrr", False),
        ([(2, 18)], "target_rrr", True),
        ([(2, 18)], "delivery_orders", True),
    ],
)
def test_features_unlock_at_their_chapter(
    completed: list[tuple[int, int]], feature: str, expected: bool
) -> None:
    assert is_unlocked(feature, completed) is expected


def test_locked_feature_message_names_the_chapter() -> None:
    with pytest.raises(HTTPException) as caught:
        require_feature("advanced_orders", [(1, 6)])

    assert caught.value.status_code == 403
    assert "Module 1, Chapter 9: The Trading Terminal" in str(caught.value.detail)


def test_capabilities_list_futures_options_and_leverage_as_later() -> None:
    caps = capabilities([(1, 6)])

    assert caps["completed_through"] == (1, 6)
    assert [item["key"] for item in caps["locked_later"]] == [  # type: ignore[index]
        "futures",
        "options",
        "leverage",
    ]


def ist(hour: int, minute: int, day: int = 2) -> datetime:
    return datetime(2026, 3, day, hour, minute, tzinfo=UTC) - timedelta(
        hours=5, minutes=30
    )


@pytest.mark.parametrize(
    ("now", "quote_age", "expected"),
    [
        (ist(10, 30), timedelta(minutes=2), True),
        (ist(9, 14), timedelta(minutes=2), False),
        (ist(15, 30), timedelta(minutes=2), False),
        (ist(10, 30, day=7), timedelta(minutes=2), False),
        (ist(10, 30), timedelta(hours=3), False),
    ],
)
def test_market_is_open_on_weekday_sessions_with_a_recent_quote(
    now: datetime, quote_age: timedelta, expected: bool
) -> None:
    assert market_open(now, now - quote_age) is expected


def test_market_is_closed_without_a_quote_time() -> None:
    assert market_open(ist(10, 30), None) is False


def test_square_off_cutoff_is_1520_ist() -> None:
    assert before_square_off(ist(15, 20)) is False
    assert before_square_off(ist(15, 19)) is True
