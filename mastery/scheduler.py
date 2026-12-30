"""SM-2 spaced repetition and mastery labels, as pure functions."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

GRADE_CORRECT = 4
GRADE_WRONG = 1
INITIAL_EASE = 2.5
MIN_EASE = 1.3
MASTERED_INTERVAL_DAYS = 21
WEAK_ACCURACY = 0.6
SECOND_REPETITION = 2
FIRST_INTERVAL_DAYS = 1
SECOND_INTERVAL_DAYS = 6
MIN_ATTEMPTS_FOR_ACCURACY = 2

Label = Literal["new", "learning", "reviewing", "mastered"]


@dataclass(frozen=True)
class ReviewState:
    ease: float = INITIAL_EASE
    interval_days: int = 0
    repetitions: int = 0
    lapses: int = 0
    due_at: datetime | None = None


def sm2_update(state: ReviewState, correct: bool, now: datetime) -> ReviewState:
    """Apply one answer. A wrong answer restarts the sequence with a 1-day interval."""
    grade = GRADE_CORRECT if correct else GRADE_WRONG
    miss = 5 - grade
    ease = max(MIN_EASE, state.ease + 0.1 - miss * (0.08 + miss * 0.02))

    if not correct:
        return replace(
            state,
            ease=ease,
            interval_days=1,
            repetitions=0,
            lapses=state.lapses + 1,
            due_at=now + timedelta(days=1),
        )

    if state.repetitions == 0:
        interval = FIRST_INTERVAL_DAYS
    elif state.repetitions == 1:
        interval = SECOND_INTERVAL_DAYS
    else:
        interval = round(state.interval_days * ease)
    return replace(
        state,
        ease=ease,
        interval_days=interval,
        repetitions=state.repetitions + 1,
        due_at=now + timedelta(days=interval),
    )


def label_for(attempts: int, repetitions: int, interval_days: int) -> Label:
    if attempts == 0:
        return "new"
    if interval_days >= MASTERED_INTERVAL_DAYS:
        return "mastered"
    if repetitions < SECOND_REPETITION:
        return "learning"
    return "reviewing"


def is_weak(attempts: int, correct: int, repetitions: int) -> bool:
    """Weak: the last answer was wrong, or accuracy is low over two or more tries."""
    if attempts == 0:
        return False
    return repetitions == 0 or (
        attempts >= MIN_ATTEMPTS_FOR_ACCURACY and correct / attempts < WEAK_ACCURACY
    )
