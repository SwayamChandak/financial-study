"""Service-level tests for recording answers and building reviews."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory
from infrastructure.database.models import (
    Concept,
    ConceptState,
    ReviewAttempt,
    User,
)
from mastery import service
from mastery.queue import REVIEW_SIZE
from mastery.seed import SeedResult, seed

NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
USER = UUID("11111111-1111-4111-8111-111111111111")
CONCEPTS: list[dict[str, Any]] = [
    {"module": 1, "name": "IPO", "chapters": [1]},
    {"module": 1, "name": "Stock exchange", "chapters": [1]},
    {"module": 1, "name": "Stop-loss", "chapters": [2]},
]


@pytest_asyncio.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = create_session_factory(engine)
    async with factory() as session:
        session.add(User(id=USER, username="tester", password_hash="x"))
        await session.commit()
        await seed(session, CONCEPTS)
        yield session
    await engine.dispose()


def result(
    text: str,
    concepts: list[str],
    *,
    correct: bool,
    chapter: tuple[int, int] = (1, 1),
    answered: bool = True,
) -> dict[str, Any]:
    return {
        "question": text,
        "options": {"A": "one", "B": "two", "C": "three", "D": "four"},
        "correct_answer": "A",
        "explanation": "Because.",
        "source": f"Module {chapter[0]}, Chapter {chapter[1]}",
        "concepts": concepts,
        "module_no": chapter[0],
        "chapter_no": chapter[1],
        "user_answer": ("A" if correct else "B") if answered else "",
        "is_correct": correct,
    }


async def state_of(db: AsyncSession, name: str) -> ConceptState | None:
    return await db.scalar(
        select(ConceptState)
        .join(Concept, Concept.id == ConceptState.concept_id)
        .where(Concept.name == name, ConceptState.user_id == USER)
    )


async def test_seed_is_idempotent_and_updates_in_place(db: AsyncSession) -> None:
    again = await seed(db, CONCEPTS)

    assert again == SeedResult()
    count = await db.scalar(select(func.count()).select_from(Concept))
    assert count == 3


async def test_quiz_results_create_state_per_tagged_concept(db: AsyncSession) -> None:
    applied = await service.record_quiz(
        db,
        USER,
        "quiz-1",
        [
            result("What is an IPO?", ["IPO"], correct=True),
            result("Who lists shares?", ["IPO", "Stock exchange"], correct=False),
        ],
        NOW,
    )
    await db.commit()

    assert applied == 3
    ipo = await state_of(db, "IPO")
    assert ipo is not None
    assert (ipo.attempts, ipo.correct) == (2, 1)
    exchange = await state_of(db, "Stock exchange")
    assert exchange is not None
    assert (exchange.attempts, exchange.correct) == (1, 0)


async def test_resubmitting_the_same_quiz_does_not_double_count(
    db: AsyncSession,
) -> None:
    results = [result("What is an IPO?", ["IPO"], correct=True)]

    await service.record_quiz(db, USER, "quiz-1", results, NOW)
    again = await service.record_quiz(db, USER, "quiz-1", results, NOW)
    await db.commit()

    assert again == 0
    ipo = await state_of(db, "IPO")
    assert ipo is not None
    assert ipo.attempts == 1
    assert await db.scalar(select(func.count()).select_from(ReviewAttempt)) == 1


async def test_unanswered_and_untagged_questions_are_not_scored(
    db: AsyncSession,
) -> None:
    applied = await service.record_quiz(
        db,
        USER,
        "quiz-1",
        [
            result("Skipped?", ["IPO"], correct=False, answered=False),
            result("No tags?", [], correct=True),
            result("Unknown tag?", ["Made up"], correct=True),
        ],
        NOW,
    )

    assert applied == 0
    assert await state_of(db, "IPO") is None


async def test_eligibility_only_covers_completed_chapters(db: AsyncSession) -> None:
    none_done = await service.eligible_concepts(db, USER, [])
    chapter_one = await service.eligible_concepts(db, USER, [(1, 1)])

    assert none_done == []
    assert sorted(v.name for v in chapter_one) == ["IPO", "Stock exchange"]
    assert all(v.attempts == 0 for v in chapter_one)


async def test_spanning_concept_opens_on_any_studied_chapter(
    db: AsyncSession,
) -> None:
    await seed(
        db,
        [*CONCEPTS, {"module": 1, "name": "Market ecosystem", "chapters": [2, 3]}],
    )

    views = await service.eligible_concepts(db, USER, [(1, 3)])

    ecosystem = next(v for v in views if v.name == "Market ecosystem")
    assert ecosystem.studied == ((1, 3),)
    assert ecosystem.remaining == ((1, 2),)
    assert ecosystem.source_chapter == (1, 3)
    assert all(v.name != "IPO" for v in views)


async def test_generation_targets_only_studied_chapters(db: AsyncSession) -> None:
    await seed(
        db,
        [*CONCEPTS, {"module": 1, "name": "Market ecosystem", "chapters": [2, 3]}],
    )

    plan = await service.build_review(db, USER, [(1, 3)], NOW)

    targets = {v.name: v.source_chapter for v in plan.needs_generation}
    assert targets == {"Market ecosystem": (1, 3)}


async def test_seed_prunes_removed_concepts_and_their_progress(
    db: AsyncSession,
) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=True)], NOW
    )
    await db.commit()

    removed = await seed(db, [c for c in CONCEPTS if c["name"] != "IPO"])

    assert removed == SeedResult(removed=1)
    assert await state_of(db, "IPO") is None
    count = await db.scalar(select(func.count()).select_from(Concept))
    assert count == 2


async def test_seed_moves_a_concept_to_different_chapters(db: AsyncSession) -> None:
    moved = [{**c, "chapters": [2]} if c["name"] == "IPO" else c for c in CONCEPTS]

    await seed(db, moved)

    assert [v.name for v in await service.eligible_concepts(db, USER, [(1, 1)])] == [
        "Stock exchange"
    ]
    assert [v.name for v in await service.eligible_concepts(db, USER, [(1, 2)])] == [
        "IPO",
        "Stop-loss",
    ]


async def test_review_prefers_due_weak_concepts_with_unseen_questions(
    db: AsyncSession,
) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=False)], NOW
    )
    await service.record_quiz(
        db,
        USER,
        "q1",
        [result("What is an exchange?", ["Stock exchange"], correct=True)],
        NOW,
    )
    # A second, never-answered question for IPO is what the review should serve.
    await service.store_generated(
        db, [result("When does an IPO price?", ["IPO"], correct=True)]
    )
    await db.commit()

    later = NOW + timedelta(days=2)
    plan = await service.build_review(db, USER, [(1, 1)], later)

    assert plan.items[0][0].name == "IPO"
    assert plan.items[0][1].text == "When does an IPO price?"
    assert plan.needs_generation == []


async def test_review_reuses_seen_question_and_asks_for_top_up(
    db: AsyncSession,
) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=False)], NOW
    )
    await db.commit()

    plan = await service.build_review(db, USER, [(1, 1)], NOW + timedelta(days=2))

    ipo = next((v, q) for v, q in plan.items if v.name == "IPO")
    assert ipo[1].text == "What is an IPO?"
    assert [v.name for v in plan.needs_topup] == ["IPO"]
    assert [v.name for v in plan.needs_generation] == ["Stock exchange"]


async def test_review_is_capped_and_skips_concepts_not_yet_due(
    db: AsyncSession,
) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=True)], NOW
    )
    await db.commit()

    plan = await service.build_review(db, USER, [(1, 1)], NOW)

    names = [v.name for v in plan.needs_generation] + [v.name for v, _ in plan.items]
    assert "IPO" not in names
    assert len(plan.items) <= REVIEW_SIZE


async def test_grading_a_review_updates_state_once(db: AsyncSession) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=False)], NOW
    )
    await db.commit()
    plan = await service.build_review(db, USER, [(1, 1)], NOW + timedelta(days=2))
    question = next(q for v, q in plan.items if v.name == "IPO")
    when = NOW + timedelta(days=2)

    first = await service.grade_review(
        db, USER, [(1, 1)], "review-1", {question.id: "a"}, when
    )
    second = await service.grade_review(
        db, USER, [(1, 1)], "review-1", {question.id: "a"}, when
    )
    await db.commit()

    assert first[0].is_correct
    assert first[0].outcomes[0].recorded
    assert not second[0].outcomes[0].recorded
    ipo = await state_of(db, "IPO")
    assert ipo is not None
    assert (ipo.attempts, ipo.correct) == (2, 1)
    assert ipo.interval_days == 1


async def test_review_grading_ignores_concepts_of_unfinished_chapters(
    db: AsyncSession,
) -> None:
    await service.record_quiz(
        db,
        USER,
        "q1",
        [result("What is a stop-loss?", ["Stop-loss"], correct=True, chapter=(1, 2))],
        NOW,
    )
    await db.commit()
    stored = await service.store_generated(
        db,
        [
            result(
                "Where to place a stop-loss?",
                ["Stop-loss"],
                correct=True,
                chapter=(1, 2),
            )
        ],
    )
    question_id = stored[0][0].id

    graded = await service.grade_review(
        db, USER, [(1, 1)], "review-1", {question_id: "A"}, NOW
    )

    assert graded[0].outcomes == []


async def test_summary_counts_due_new_and_weak(db: AsyncSession) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=False)], NOW
    )
    await db.commit()
    views = await service.eligible_concepts(db, USER, [(1, 1)])

    summary = service.summary(views, NOW + timedelta(days=2))

    assert summary["due"] == 1
    assert summary["new"] == 1
    assert summary["weak"] == 1
    assert summary["tracked"] == 1
    assert summary["accuracy"] == 0.0
    assert summary["review_size"] == 2


async def test_unrelated_user_has_no_state(db: AsyncSession) -> None:
    await service.record_quiz(
        db, USER, "q1", [result("What is an IPO?", ["IPO"], correct=True)], NOW
    )
    await db.commit()

    views = await service.eligible_concepts(db, uuid4(), [(1, 1)])

    assert all(v.attempts == 0 for v in views)
