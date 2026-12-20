"""Trade facts, review topics, and citation validation (no network, no LLM)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from trading.analysis import entry_context, tags_for
from trading.review import Evidence, IssueDraft, ReviewDraft, compose

DAY = 86_400
START = datetime(2025, 6, 2, 4, 0, tzinfo=UTC)


def daily(closes: list[float], volumes: list[float] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "time": int((START + timedelta(days=i)).timestamp()),
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": (volumes or [1000.0] * len(closes))[i],
        }
        for i, close in enumerate(closes)
    ]


def facts(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "symbol": "RELIANCE.NS",
        "product": "CNC",
        "direction": "LONG",
        "stop_loss_set": True,
        "target_set": True,
        "reward_to_risk": 2.0,
        "trend": "uptrend",
        "rsi": 55.0,
        "near_support": False,
        "near_resistance": False,
        "volume_vs_avg": 1.0,
        "exited_by_stop": False,
        "entered_after_hours": False,
        "pnl": 100.0,
        "held_seconds": 86_400,
    }
    return {**base, **changes}


def keys(**changes: Any) -> list[str]:
    return [tag.key for tag in tags_for(facts(**changes))]


def test_a_well_planned_trade_has_no_process_problems() -> None:
    assert keys() == ["good_process"]


def test_missing_stop_loss_and_target_are_flagged() -> None:
    assert keys(stop_loss_set=False) == ["no_stop_loss"]
    assert keys(target_set=False, reward_to_risk=None) == ["no_target"]
    assert keys(reward_to_risk=0.5) == ["poor_reward_to_risk"]


def test_trading_against_the_trend_is_flagged_for_both_directions() -> None:
    assert "against_trend" in keys(trend="downtrend")
    assert "against_trend" in keys(direction="SHORT", trend="uptrend")
    assert "against_trend" not in keys(trend="sideways")


def test_levels_and_rsi_matter_by_direction() -> None:
    assert "near_resistance" in keys(near_resistance=True)
    assert "near_resistance" not in keys(direction="SHORT", near_resistance=True)
    assert "overbought_entry" in keys(rsi=75.0)
    assert "oversold_short" in keys(direction="SHORT", rsi=20.0)
    assert "thin_volume" in keys(volume_vs_avg=0.4)


def test_product_and_exit_details_are_flagged() -> None:
    tags = keys(
        direction="SHORT",
        product="MIS",
        exited_by_stop=True,
        entered_after_hours=True,
        pnl=-50.0,
        held_seconds=120,
    )

    assert {"short_selling", "intraday", "stop_hit", "after_hours_fill"} <= set(tags)
    assert "quick_loss" in tags


def test_entry_context_reads_trend_rsi_and_volume() -> None:
    rising = [100 + i for i in range(80)]
    context = entry_context(daily(rising), START + timedelta(days=79))

    assert context["trend"] == "uptrend"
    assert context["rsi"] == 100.0
    assert context["volume_vs_avg"] == 1.0

    falling = [200 - i for i in range(80)]
    assert (
        entry_context(daily(falling), START + timedelta(days=79))["trend"]
        == "downtrend"
    )


def test_entry_context_ignores_candles_after_the_entry_day() -> None:
    closes = [100.0] * 60 + [300.0] * 20
    context = entry_context(daily(closes), START + timedelta(days=59))

    assert context["trend"] == "sideways"


def test_entry_context_without_enough_history_is_empty() -> None:
    context = entry_context(daily([100.0] * 5), START + timedelta(days=4))

    assert context["trend"] is None
    assert context["rsi"] is None


def passage(module: int, chapter: int, title: str) -> Evidence:
    return Evidence(module, chapter, title, "", "text", 0)


def test_compose_drops_citations_that_were_not_retrieved() -> None:
    tags = tags_for(facts(stop_loss_set=False))
    by_tag = {"no_stop_loss": [passage(1, 9, "The Trading Terminal")]}
    draft = ReviewDraft(
        summary=" A fair trade. ",
        went_well=["  ", "Followed the trend."],
        issues=[
            IssueDraft(observation="Invented chapter", module=9, chapter=9),
            IssueDraft(observation="No stop-loss", module=1, chapter=9),
        ],
        next_steps=["Place a stop-loss."],
    )

    result = compose(draft, tags, by_tag)

    assert result["summary"] == "A fair trade."
    assert result["went_well"] == ["Followed the trend."]
    assert result["issues"] == [
        {
            "observation": "No stop-loss",
            "module": 1,
            "chapter": 9,
            "chapter_title": "The Trading Terminal",
        }
    ]


def test_compose_fills_uncovered_topics_from_the_retrieved_passages() -> None:
    tags = tags_for(facts(stop_loss_set=False, trend="downtrend"))
    by_tag = {
        "no_stop_loss": [passage(1, 9, "The Trading Terminal")],
        "against_trend": [passage(2, 4, "Getting Started with Candlesticks")],
    }
    draft = ReviewDraft(
        summary="Review",
        issues=[IssueDraft(observation="No stop", module=1, chapter=9)],
    )

    result = compose(draft, tags, by_tag)

    chapters = [(i["module"], i["chapter"]) for i in result["issues"]]
    assert chapters == [(1, 9), (2, 4)]
    assert result["issues"][1]["observation"].startswith("The buy was taken")


def test_a_clean_trade_produces_no_invented_issues() -> None:
    tags = tags_for(facts())
    by_tag = {"good_process": [passage(2, 18, "The Dow Theory (Part 2)")]}

    result = compose(ReviewDraft(summary="Nicely done."), tags, by_tag)

    assert result["issues"] == []
