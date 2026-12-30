"""Order eligible concepts for a review session."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from mastery.scheduler import ReviewState, is_weak, label_for

REVIEW_SIZE = 5
Chapter = tuple[int, int]


@dataclass(frozen=True)
class ConceptView:
    """An eligible concept joined with the learner's scheduling state."""

    concept_id: UUID
    slug: str
    name: str
    module_no: int
    chapters: tuple[Chapter, ...]
    studied: tuple[Chapter, ...]
    attempts: int
    correct: int
    state: ReviewState

    @property
    def remaining(self) -> tuple[Chapter, ...]:
        return tuple(c for c in self.chapters if c not in self.studied)

    @property
    def source_chapter(self) -> Chapter:
        """The studied chapter whose text generates this concept's questions."""
        return self.studied[0]

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.attempts if self.attempts else None

    @property
    def label(self) -> str:
        return label_for(
            self.attempts, self.state.repetitions, self.state.interval_days
        )

    @property
    def weak(self) -> bool:
        return is_weak(self.attempts, self.correct, self.state.repetitions)

    def is_due(self, now: datetime) -> bool:
        return (
            self.attempts > 0
            and self.state.due_at is not None
            and (self.state.due_at <= now)
        )


def order_for_review(concepts: list[ConceptView], now: datetime) -> list[ConceptView]:
    """Due concepts by lowest accuracy then most overdue, then never-quizzed ones."""
    due = [c for c in concepts if c.is_due(now)]
    due.sort(key=lambda c: (c.accuracy or 0.0, c.state.due_at or now, c.slug))
    new = [c for c in concepts if c.attempts == 0]
    new.sort(key=lambda c: (c.module_no, c.source_chapter, c.slug))
    return due + new
