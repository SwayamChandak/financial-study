"""Persist answers, update SM-2 state, and build review sessions."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.models import (
    Concept,
    ConceptChapter,
    ConceptState,
    Question,
    QuestionConcept,
    ReviewAttempt,
)
from mastery.queue import REVIEW_SIZE, ConceptView, order_for_review
from mastery.scheduler import ReviewState, label_for, sm2_update
from mastery.text import question_hash

Chapter = tuple[int, int]
Origin = str
MIN_OPTIONS = 2


@dataclass(frozen=True)
class StoredQuestion:
    id: UUID
    text: str
    options: dict[str, str]
    correct_answer: str
    explanation: str
    source: str
    module_no: int
    chapter_no: int


@dataclass(frozen=True)
class ReviewPlan:
    items: list[tuple[ConceptView, StoredQuestion]]
    needs_generation: list[ConceptView]
    needs_topup: list[ConceptView]


@dataclass(frozen=True)
class ConceptOutcome:
    name: str
    state: ReviewState
    attempts: int
    correct: int
    recorded: bool

    @property
    def label(self) -> str:
        return label_for(
            self.attempts, self.state.repetitions, self.state.interval_days
        )


@dataclass(frozen=True)
class ReviewResult:
    question: StoredQuestion
    user_answer: str
    is_correct: bool
    outcomes: list[ConceptOutcome]


def aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive timestamps; storage is always UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def stored_question(question: Question) -> StoredQuestion:
    return StoredQuestion(
        id=question.id,
        text=question.text,
        options=dict(question.options),
        correct_answer=question.correct_answer,
        explanation=question.explanation,
        source=question.source,
        module_no=question.module_no,
        chapter_no=question.chapter_no,
    )


def public_question(question: StoredQuestion) -> dict[str, Any]:
    return {
        "id": str(question.id),
        "question": question.text,
        "options": question.options,
    }


async def _chapters_of(session: AsyncSession) -> dict[UUID, tuple[Chapter, ...]]:
    rows = await session.execute(
        select(
            ConceptChapter.concept_id,
            ConceptChapter.module_no,
            ConceptChapter.chapter_no,
        ).order_by(ConceptChapter.module_no, ConceptChapter.chapter_no)
    )
    chapters: dict[UUID, list[Chapter]] = {}
    for concept_id, module_no, chapter_no in rows.all():
        chapters.setdefault(concept_id, []).append((module_no, chapter_no))
    return {concept_id: tuple(items) for concept_id, items in chapters.items()}


async def concept_names_by_chapter(session: AsyncSession) -> dict[Chapter, list[str]]:
    rows = await session.execute(
        select(ConceptChapter.module_no, ConceptChapter.chapter_no, Concept.name)
        .join(Concept, Concept.id == ConceptChapter.concept_id)
        .order_by(ConceptChapter.module_no, ConceptChapter.chapter_no, Concept.name)
    )
    names: dict[Chapter, list[str]] = {}
    for module_no, chapter_no, name in rows.all():
        names.setdefault((module_no, chapter_no), []).append(name)
    return names


async def eligible_concepts(
    session: AsyncSession, user_id: UUID, completed: Iterable[Chapter]
) -> list[ConceptView]:
    """Concepts with at least one studied chapter, joined with this learner's state."""
    done = set(completed)
    chapters = await _chapters_of(session)
    concepts = list(
        await session.scalars(select(Concept).order_by(Concept.module_no, Concept.name))
    )
    states = {
        s.concept_id: s
        for s in await session.scalars(
            select(ConceptState).where(ConceptState.user_id == user_id)
        )
    }
    views: list[ConceptView] = []
    for concept in concepts:
        linked = chapters.get(concept.id, ())
        studied = tuple(chapter for chapter in linked if chapter in done)
        if not studied:
            continue
        row = states.get(concept.id)
        state = (
            ReviewState()
            if row is None
            else ReviewState(
                ease=row.ease,
                interval_days=row.interval_days,
                repetitions=row.repetitions,
                lapses=row.lapses,
                due_at=aware(row.due_at),
            )
        )
        views.append(
            ConceptView(
                concept_id=concept.id,
                slug=concept.slug,
                name=concept.name,
                module_no=concept.module_no,
                chapters=linked,
                studied=studied,
                attempts=row.attempts if row else 0,
                correct=row.correct if row else 0,
                state=state,
            )
        )
    return views


async def _apply_answer(  # noqa: PLR0913
    session: AsyncSession,
    user_id: UUID,
    concept: Concept,
    question_id: UUID,
    batch_id: str,
    origin: Origin,
    correct: bool,
    now: datetime,
) -> ConceptOutcome:
    """Record one answer against one concept; repeats of the same answer are no-ops."""
    row = await session.get(ConceptState, (user_id, concept.id))
    if row is None:
        row = ConceptState(
            user_id=user_id,
            concept_id=concept.id,
            ease=ReviewState().ease,
            interval_days=0,
            repetitions=0,
            lapses=0,
            attempts=0,
            correct=0,
        )
        session.add(row)
        await session.flush()

    prior = ReviewState(
        ease=row.ease,
        interval_days=row.interval_days,
        repetitions=row.repetitions,
        lapses=row.lapses,
        due_at=aware(row.due_at),
    )
    seen = await session.scalar(
        select(ReviewAttempt.id).where(
            ReviewAttempt.user_id == user_id,
            ReviewAttempt.batch_id == batch_id,
            ReviewAttempt.question_id == question_id,
            ReviewAttempt.concept_id == concept.id,
        )
    )
    if seen is not None:
        return ConceptOutcome(concept.name, prior, row.attempts, row.correct, False)

    updated = sm2_update(prior, correct, now)
    session.add(
        ReviewAttempt(
            user_id=user_id,
            question_id=question_id,
            concept_id=concept.id,
            origin=origin,
            batch_id=batch_id,
            is_correct=correct,
            answered_at=now,
            prior_ease=prior.ease,
            prior_interval_days=prior.interval_days,
            prior_due_at=prior.due_at,
        )
    )
    row.ease = updated.ease
    row.interval_days = updated.interval_days
    row.repetitions = updated.repetitions
    row.lapses = updated.lapses
    row.due_at = updated.due_at
    row.last_reviewed_at = now
    row.attempts += 1
    row.correct += int(correct)
    await session.flush()
    return ConceptOutcome(concept.name, updated, row.attempts, row.correct, True)


def _valid_question(data: dict[str, Any]) -> bool:
    options = data.get("options")
    return (
        bool(str(data.get("question", "")).strip())
        and isinstance(options, dict)
        and len(options) >= MIN_OPTIONS  # pyright: ignore[reportUnknownArgumentType]
        and str(data.get("correct_answer", "")).strip().upper() in options
    )


async def _chapter_concepts(
    session: AsyncSession, cache: dict[Chapter, dict[str, Concept]], chapter: Chapter
) -> dict[str, Concept]:
    if chapter not in cache:
        rows = await session.scalars(
            select(Concept)
            .join(ConceptChapter, ConceptChapter.concept_id == Concept.id)
            .where(
                ConceptChapter.module_no == chapter[0],
                ConceptChapter.chapter_no == chapter[1],
            )
        )
        cache[chapter] = {c.name.lower(): c for c in rows}
    return cache[chapter]


async def _store_question(
    session: AsyncSession,
    data: dict[str, Any],
    chapter: Chapter,
    concepts: list[Concept],
) -> Question:
    """Insert the question if new and make sure it is linked to *concepts*."""
    text = str(data["question"]).strip()
    digest = question_hash(text)
    question = await session.scalar(
        select(Question).where(Question.content_hash == digest)
    )
    if question is None:
        question = Question(
            content_hash=digest,
            module_no=chapter[0],
            chapter_no=chapter[1],
            text=text,
            options={str(k): str(v) for k, v in data["options"].items()},
            correct_answer=str(data["correct_answer"]).strip().upper(),
            explanation=str(data.get("explanation", "")),
            source=str(data.get("source", ""))[:80],
        )
        session.add(question)
        await session.flush()
    for concept in concepts:
        if await session.get(QuestionConcept, (question.id, concept.id)) is None:
            session.add(QuestionConcept(question_id=question.id, concept_id=concept.id))
    await session.flush()
    return question


def _chapter_of(data: dict[str, Any]) -> Chapter | None:
    module_no, chapter_no = data.get("module_no"), data.get("chapter_no")
    if isinstance(module_no, int) and isinstance(chapter_no, int):
        return (module_no, chapter_no)
    return None


async def store_generated(
    session: AsyncSession, questions: Sequence[dict[str, Any]]
) -> list[tuple[Question, str]]:
    """Persist generated questions; returns each with its primary concept name."""
    cache: dict[Chapter, dict[str, Concept]] = {}
    stored: list[tuple[Question, str]] = []
    for data in questions:
        chapter = _chapter_of(data)
        if chapter is None or not _valid_question(data):
            continue
        known = await _chapter_concepts(session, cache, chapter)
        names = [str(n) for n in cast("list[Any]", data.get("concepts") or [])]
        linked = [known[n.lower()] for n in names if n.lower() in known]
        if not linked:
            continue
        question = await _store_question(session, data, chapter, linked)
        stored.append((question, linked[0].name))
    return stored


async def record_quiz(
    session: AsyncSession,
    user_id: UUID,
    quiz_id: str,
    results: Sequence[dict[str, Any]],
    now: datetime,
) -> int:
    """Store answered questions, update concept state; returns answers applied."""
    cache: dict[Chapter, dict[str, Concept]] = {}
    applied = 0
    for result in results:
        chapter = _chapter_of(result)
        names = [str(n) for n in cast("list[Any]", result.get("concepts") or [])]
        data = {
            "question": result.get("question", ""),
            "options": result.get("options"),
            "correct_answer": result.get("correct_answer", ""),
            "explanation": result.get("explanation", ""),
            "source": result.get("source", ""),
        }
        if chapter is None or not names or not _valid_question(data):
            continue
        known = await _chapter_concepts(session, cache, chapter)
        linked = [known[n.lower()] for n in names if n.lower() in known]
        if not linked:
            continue
        question = await _store_question(session, data, chapter, linked)
        if not str(result.get("user_answer", "")).strip():
            continue
        correct = bool(result.get("is_correct"))
        for concept in linked:
            outcome = await _apply_answer(
                session, user_id, concept, question.id, quiz_id, "quiz", correct, now
            )
            applied += int(outcome.recorded)
    return applied


async def build_review(
    session: AsyncSession,
    user_id: UUID,
    completed: Iterable[Chapter],
    now: datetime,
) -> ReviewPlan:
    """Pick up to REVIEW_SIZE stored questions, preferring ones not yet answered."""
    ordered = order_for_review(
        await eligible_concepts(session, user_id, completed), now
    )
    if not ordered:
        return ReviewPlan([], [], [])

    rows = await session.execute(
        select(QuestionConcept.concept_id, Question)
        .join(Question, Question.id == QuestionConcept.question_id)
        .where(QuestionConcept.concept_id.in_([v.concept_id for v in ordered]))
        .order_by(Question.created_at, Question.id)
    )
    by_concept: dict[UUID, list[Question]] = {}
    for concept_id, question in rows.all():
        by_concept.setdefault(concept_id, []).append(question)

    question_ids = {q.id for qs in by_concept.values() for q in qs}
    last_answered: dict[UUID, datetime] = {}
    if question_ids:
        answered = await session.execute(
            select(ReviewAttempt.question_id, func.max(ReviewAttempt.answered_at))
            .where(
                ReviewAttempt.user_id == user_id,
                ReviewAttempt.question_id.in_(question_ids),
            )
            .group_by(ReviewAttempt.question_id)
        )
        for question_id, when in answered.all():
            last_answered[question_id] = aware(when) or now

    items: list[tuple[ConceptView, StoredQuestion]] = []
    needs_generation: list[ConceptView] = []
    needs_topup: list[ConceptView] = []
    used: set[UUID] = set()
    for view in ordered:
        if len(items) >= REVIEW_SIZE:
            break
        options = [q for q in by_concept.get(view.concept_id, []) if q.id not in used]
        if not options:
            needs_generation.append(view)
            continue
        unseen = [q for q in options if q.id not in last_answered]
        if unseen:
            chosen = unseen[0]
        else:
            chosen = min(options, key=lambda q: last_answered[q.id])
            needs_topup.append(view)
        used.add(chosen.id)
        items.append((view, stored_question(chosen)))
    return ReviewPlan(items, needs_generation[: REVIEW_SIZE - len(items)], needs_topup)


async def grade_review(  # noqa: PLR0913
    session: AsyncSession,
    user_id: UUID,
    completed: Iterable[Chapter],
    batch_id: str,
    answers: dict[UUID, str],
    now: datetime,
) -> list[ReviewResult]:
    done = set(completed)
    if not answers:
        return []
    questions = list(
        await session.scalars(select(Question).where(Question.id.in_(list(answers))))
    )
    links = await session.execute(
        select(QuestionConcept.question_id, Concept)
        .join(Concept, Concept.id == QuestionConcept.concept_id)
        .where(QuestionConcept.question_id.in_([q.id for q in questions]))
        .order_by(Concept.name)
    )
    chapters = await _chapters_of(session)
    concepts_for: dict[UUID, list[Concept]] = {}
    for question_id, concept in links.all():
        if any(chapter in done for chapter in chapters.get(concept.id, ())):
            concepts_for.setdefault(question_id, []).append(concept)

    results: list[ReviewResult] = []
    for question in sorted(questions, key=lambda q: str(q.id)):
        given = answers[question.id].strip().upper()
        correct = given == question.correct_answer.strip().upper()
        outcomes = [
            await _apply_answer(
                session, user_id, concept, question.id, batch_id, "review", correct, now
            )
            for concept in concepts_for.get(question.id, [])
        ]
        results.append(
            ReviewResult(stored_question(question), given, correct, outcomes)
        )
    return results


def summary(views: Sequence[ConceptView], now: datetime) -> dict[str, Any]:
    due = sum(1 for v in views if v.is_due(now))
    new = sum(1 for v in views if v.attempts == 0)
    attempts = sum(v.attempts for v in views)
    correct = sum(v.correct for v in views)
    return {
        "due": due,
        "new": new,
        "weak": sum(1 for v in views if v.weak),
        "tracked": sum(1 for v in views if v.attempts > 0),
        "total": len(views),
        "accuracy": round(correct / attempts, 3) if attempts else None,
        "review_size": min(REVIEW_SIZE, due + new),
    }


def concept_stats(views: Sequence[ConceptView], now: datetime) -> list[dict[str, Any]]:
    return [
        {
            "slug": v.slug,
            "name": v.name,
            "module_no": v.module_no,
            "chapters": [list(c) for c in v.chapters],
            "studied": [list(c) for c in v.studied],
            "remaining": [list(c) for c in v.remaining],
            "attempts": v.attempts,
            "correct": v.correct,
            "accuracy": None if v.accuracy is None else round(v.accuracy, 3),
            "label": v.label,
            "weak": v.weak,
            "due": v.is_due(now),
            "due_at": v.state.due_at.isoformat() if v.state.due_at else None,
            "interval_days": v.state.interval_days,
        }
        for v in views
    ]
