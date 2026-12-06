"""Hand-verified indicator and comparison math for market series."""

from __future__ import annotations

import pytest

from frontend.market_analysis import (
    align,
    beta,
    candle_patterns,
    daily_returns,
    pearson,
    rebase,
    rsi,
    rsi_signals,
    session_date,
    sma,
    sma_crosses,
    support_resistance,
)


def _candle(high: float, low: float, close: float) -> dict[str, float]:
    return {"high": high, "low": low, "close": close, "open": close}


def test_sma_matches_hand_computed_averages() -> None:
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_sma_crossings_detect_golden_and_death_cross() -> None:
    times = [1000 + i * 86400 for i in range(5)]
    golden = sma_crosses(times, [10, 10, 10, 12, 12], fast=2, slow=3)
    assert golden == [{"time": times[3], "kind": "golden", "value": 12}]

    death = sma_crosses(times, [12, 12, 12, 10, 10], fast=2, slow=3)
    assert death == [{"time": times[3], "kind": "death", "value": 10}]


def test_sma_crossings_ignore_flat_series() -> None:
    times = [1000 + i * 86400 for i in range(80)]
    assert sma_crosses(times, [50.0] * 80) == []


def test_rsi_is_100_when_only_gains_and_0_when_only_losses() -> None:
    up = rsi([float(i) for i in range(1, 21)], 14)
    assert up[14:] == [100.0] * 6
    down = rsi([float(i) for i in range(20, 0, -1)], 14)
    assert down[14:] == [0.0] * 6


def test_rsi_needs_a_full_period_before_emitting() -> None:
    assert rsi([1.0, 2.0, 3.0], 14) == [None, None, None]


def test_rsi_matches_wilder_smoothing_example() -> None:
    values = rsi([10.0, 11.0, 10.0, 12.0, 11.0], 3)
    assert values[:3] == [None, None, None]
    assert values[3] == pytest.approx(75.0)
    assert values[4] == pytest.approx(100 - 100 / 2.2)


def test_rsi_signals_mark_zone_entries_only() -> None:
    times = [100 + i for i in range(6)]
    values = [None, 60.0, 72.0, 65.0, 28.0, 35.0]
    assert rsi_signals(times, values) == [
        {"time": 102, "kind": "overbought", "value": 72.0},
        {"time": 104, "kind": "oversold", "value": 28.0},
    ]


def test_support_resistance_clusters_pivots_and_labels_relative_to_last_close() -> None:
    candles = [_candle(100, 99, 100) for _ in range(17)]
    for index, high in {3: 110.5, 10: 110.6}.items():
        candles[index] = _candle(high, 99, 100)
    for index, low in {6: 95.0, 13: 95.2}.items():
        candles[index] = _candle(100, low, 100)

    levels = support_resistance(candles)

    assert [level["kind"] for level in levels] == ["support", "resistance"]
    assert levels[0]["price"] == pytest.approx(95.1)
    assert levels[1]["price"] == pytest.approx(110.55)
    assert all(level["touches"] == 2 for level in levels)


def test_support_resistance_ignores_short_series() -> None:
    assert support_resistance([_candle(10, 9, 9.5)] * 3) == []


def test_session_date_uses_ist_day_boundaries() -> None:
    assert session_date(1700000000) == 19676
    assert session_date(1700000300) == session_date(1700000000)


def test_align_inner_joins_on_session_date() -> None:
    day = 86400
    stock = [(1700000000, 1.0), (1700000000 + day, 2.0), (1700000000 + 2 * day, 3.0)]
    bench = [(1700000300, 10.0), (1700000000 + 2 * day, 30.0)]
    times, stock_values, bench_values = align(stock, bench)
    assert times == [1700000000, 1700000000 + 2 * day]
    assert stock_values == [1.0, 3.0]
    assert bench_values == [10.0, 30.0]


def test_rebase_sets_first_value_to_100() -> None:
    assert rebase([50.0, 55.0, 25.0]) == pytest.approx([100.0, 110.0, 50.0])


def test_daily_returns_are_simple_percent_changes() -> None:
    assert daily_returns([100.0, 110.0, 99.0]) == pytest.approx([0.1, -0.1])


def test_pearson_is_one_for_linear_and_minus_one_for_inverse() -> None:
    assert pearson([1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0]) == pytest.approx(1.0)
    assert pearson([1.0, 2.0, 3.0, 4.0], [-1.0, -2.0, -3.0, -4.0]) == pytest.approx(
        -1.0
    )


def test_pearson_is_none_for_zero_variance_or_short_input() -> None:
    assert pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None
    assert pearson([1.0], [2.0]) is None


def test_beta_equals_slope_of_known_relationship() -> None:
    bench = [0.01 * ((i % 5) - 2) + 0.001 * i for i in range(40)]
    stock = [1.5 * value for value in bench]
    assert beta(stock, bench) == pytest.approx(1.5)


def test_beta_is_none_below_minimum_points_or_flat_benchmark() -> None:
    bench = [0.01 * ((i % 5) - 2) for i in range(10)]
    assert beta(bench, bench) is None
    flat = [0.0] * 40
    assert beta(flat, flat) is None


def _ohlc(time_: int, open_: float, high: float, low: float, close: float) -> dict[str, float]:
    return {"time": time_, "open": open_, "high": high, "low": low, "close": close}


def test_candle_patterns_flags_doji_when_open_and_close_nearly_equal() -> None:
    patterns = candle_patterns([_ohlc(1, 100.0, 110.0, 90.0, 100.5)])
    assert patterns == [{"time": 1, "kind": "doji", "price": 100.5}]


def test_candle_patterns_flags_spinning_top_with_small_body_and_both_wicks() -> None:
    patterns = candle_patterns([_ohlc(2, 100.0, 110.0, 90.0, 104.0)])
    assert patterns == [{"time": 2, "kind": "spinning_top", "price": 104.0}]


def test_candle_patterns_flags_bullish_marubozu_without_wicks() -> None:
    marubozu = _ohlc(3, 100.0, 110.0, 100.0, 110.0)
    assert candle_patterns([marubozu]) == [
        {"time": 3, "kind": "bullish_marubozu", "price": 110.0}
    ]


def _flat(time_: int, close: float) -> dict[str, float]:
    return _ohlc(time_, close, close, close, close)


def test_candle_patterns_hammer_needs_prior_downtrend() -> None:
    down = [_flat(i, 110.0 - i) for i in range(5)]
    hammer = _ohlc(5, 105.0, 106.0, 98.0, 106.0)
    assert candle_patterns([*down, hammer])[-1]["kind"] == "hammer"
    assert candle_patterns([hammer]) == []


def test_candle_patterns_shooting_star_needs_prior_uptrend() -> None:
    up = [_flat(i, 100.0 + i) for i in range(5)]
    star = _ohlc(5, 104.0, 113.0, 104.0, 105.0)
    assert candle_patterns([*up, star])[-1]["kind"] == "shooting_star"


def test_candle_patterns_bullish_engulfing_after_downtrend() -> None:
    prefix = [_flat(i, 120.0 - i) for i in range(9)]
    first = _ohlc(9, 112.0, 113.0, 109.0, 110.0)
    second = _ohlc(10, 109.0, 114.0, 108.0, 113.0)
    kinds = [pattern["kind"] for pattern in candle_patterns([*prefix, first, second])]
    assert kinds == ["bullish_engulfing"]


def test_candle_patterns_morning_star_after_downtrend() -> None:
    prefix = [_flat(i, 120.0 - i) for i in range(8)]
    long_bear = _ohlc(8, 114.0, 114.2, 111.8, 112.0)
    small = _ohlc(9, 111.5, 111.8, 110.8, 111.2)
    bull = _ohlc(10, 111.0, 116.0, 110.5, 115.0)
    kinds = [pattern["kind"] for pattern in candle_patterns([*prefix, long_bear, small, bull])]
    assert kinds[-1] == "morning_star"


def test_candle_patterns_skips_zero_range_candles() -> None:
    assert candle_patterns([_ohlc(5, 100.0, 100.0, 100.0, 100.0)]) == []
