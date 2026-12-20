"""Which trading features each completed chapter unlocks (Modules 1 and 2)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from fastapi import HTTPException

from learning.service import Chapter, has_completed_through

CHAPTER_TITLES: dict[Chapter, str] = {
    (1, 6): "The Stock Markets",
    (1, 7): "The Stock Market Index",
    (1, 9): "The Trading Terminal",
    (2, 18): "The Dow Theory (Part 2)",
}


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    description: str
    requires: Chapter


FEATURES: tuple[Feature, ...] = (
    Feature(
        "delivery_orders",
        "Market orders and delivery buying",
        "Buy and sell shares at the market price and keep them as delivery (CNC) "
        "holdings, with absolute and annualised returns.",
        (1, 6),
    ),
    Feature(
        "benchmark",
        "Nifty 50 benchmark",
        "Compare your portfolio return with the Nifty 50 index.",
        (1, 7),
    ),
    Feature(
        "advanced_orders",
        "Limit, SL and SL-M orders",
        "Limit, stop-loss (SL) and stop-loss market (SL-M) orders, the order book "
        "and trade book, and modifying or cancelling pending orders.",
        (1, 9),
    ),
    Feature(
        "intraday_short",
        "Intraday and short selling",
        "Intraday (MIS) positions that are squared off at 15:20, including selling "
        "first to profit from a falling price.",
        (1, 9),
    ),
    Feature(
        "target_rrr",
        "Target and reward-to-risk",
        "Set a target price and see the reward-to-risk ratio of your plan.",
        (2, 18),
    ),
)

LOCKED_LATER: tuple[tuple[str, str], ...] = (
    ("futures", "Futures"),
    ("options", "Options"),
    ("leverage", "Margin and leverage"),
)

_BY_KEY = {feature.key: feature for feature in FEATURES}


def requirement_text(chapter: Chapter) -> str:
    title = CHAPTER_TITLES.get(chapter)
    suffix = f": {title}" if title else ""
    return f"Module {chapter[0]}, Chapter {chapter[1]}{suffix}"


def is_unlocked(feature: str, completed: Iterable[Chapter]) -> bool:
    return has_completed_through(completed, _BY_KEY[feature].requires)


def require_feature(feature: str, completed: Iterable[Chapter]) -> None:
    """Raise a 403 explaining which chapter unlocks *feature*."""
    if not is_unlocked(feature, completed):
        spec = _BY_KEY[feature]
        raise HTTPException(
            403,
            f"{spec.label} unlocks after you finish "
            f"{requirement_text(spec.requires)}.",
        )


def capabilities(completed: Iterable[Chapter]) -> dict[str, object]:
    done = list(completed)
    return {
        "completed_through": max(done) if done else None,
        "features": [
            {
                "key": feature.key,
                "label": feature.label,
                "description": feature.description,
                "unlocked": is_unlocked(feature.key, done),
                "requires": {
                    "module": feature.requires[0],
                    "chapter": feature.requires[1],
                    "title": CHAPTER_TITLES.get(feature.requires, ""),
                },
            }
            for feature in FEATURES
        ],
        "locked_later": [
            {"key": key, "label": label, "message": "Unlocks in a later module."}
            for key, label in LOCKED_LATER
        ],
    }
