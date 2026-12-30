"""Tests for SM-2 scheduling, mastery labels, and review ordering."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from mastery.queue import ConceptView, order_for_review
from mastery.scheduler import (
    MIN_EASE,
    ReviewState,
    is_weak,
    label_for,
    sm2_update,
)

NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def test_correct_answers_grow_intervals_one_six_then_by_ease() -> None:
    state = ReviewState()

    state = sm2_update(state, True, NOW)
    assert (state.interval_days, state.repetitions) == (1, 1)
    assert state.due_at == NOW + timedelta(days=1)

    state = sm2_update(state, True, NOW)
    assert (state.interval_days, state.repetitions) == (6, 2)

    state = sm2_update(state, True, NOW)
    assert state.interval_days == round(6 * state.ease)
    assert state.repetitions == 3


def test_correct_answer_keeps_ease_steady() -> None:
    state = sm2_update(ReviewState(), True, NOW)

    assert state.ease == 2.5


def test_wrong_answer_restarts_sequence_and_counts_a_lapse() -> None:
    state = ReviewState(ease=2.5, interval_days=15, repetitions=3, lapses=0)

    state = sm2_update(state, False, NOW)

    assert state.repetitions == 0
    assert state.interval_days == 1
    assert state.lapses == 1
    assert state.due_at == NOW + timedelta(days=1)
    assert state.ease < 2.5


def test_ease_never_drops_below_the_floor() -> None:
    state = ReviewState()
    for _ in range(10):
        state = sm2_update(state, False, NOW)

    assert state.ease == MIN_EASE


def test_labels_follow_attempts_repetitions_and_interval() -> None:
    assert label_for(0, 0, 0) == "new"
    assert label_for(1, 1, 1) == "learning"
    assert label_for(3, 2, 6) == "reviewing"
    assert label_for(5, 4, 21) == "mastered"


def test_weak_when_last_answer_missed_or_accuracy_low() -> None:
    assert not is_weak(0, 0, 0)
    assert is_weak(1, 0, 0)
    assert is_weak(4, 2, 3)
    assert not is_weak(4, 3, 3)


def view(
    slug: str, attempts: int, correct: int, due_in_days: float | None
) -> ConceptView:
    state = ReviewState(
        due_at=None if due_in_days is None else NOW + timedelta(days=due_in_days)
    )
    chapter = ((1, 1),)
    return ConceptView(
        concept_id=uuid4(),
        slug=slug,
        name=slug,
        module_no=1,
        chapters=chapter,
        studied=chapter,
        attempts=attempts,
        correct=correct,
        state=state,
    )


def test_review_order_is_weakest_due_first_then_new_and_skips_future() -> None:
    overdue_weak = view("weak", 4, 1, -3)
    overdue_ok = view("ok", 4, 4, -5)
    future = view("future", 3, 3, 4)
    new = view("new", 0, 0, None)

    ordered = order_for_review([new, future, overdue_ok, overdue_weak], NOW)

    assert [c.slug for c in ordered] == ["weak", "ok", "new"]


def test_equal_accuracy_orders_by_most_overdue() -> None:
    older = view("older", 2, 1, -9)
    newer = view("newer", 2, 1, -1)

    ordered = order_for_review([newer, older], NOW)

    assert [c.slug for c in ordered] == ["older", "newer"]


def test_remaining_chapters_are_those_not_yet_studied() -> None:
    spanning = ConceptView(
        concept_id=uuid4(),
        slug="ecosystem",
        name="Market ecosystem",
        module_no=1,
        chapters=((1, 2), (1, 3), (1, 10)),
        studied=((1, 3),),
        attempts=0,
        correct=0,
        state=ReviewState(),
    )

    assert spanning.remaining == ((1, 2), (1, 10))
    assert spanning.source_chapter == (1, 3)
