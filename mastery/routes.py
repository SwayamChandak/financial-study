"""Mastery and spaced-repetition review endpoints, all behind sign-in."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from langsmith import tracing_context  # pyright: ignore[reportUnknownVariableType]

from auth.deps import CurrentUser, current_user
from infrastructure.database.session import Session, session_factory
from learning.service import completed_chapters
from llm.credentials import CredentialStoreError
from llm.routes import session_id
from mastery import service
from mastery.queue import REVIEW_SIZE, ConceptView
from mastery.schemas import ReviewSubmit

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/mastery", tags=["Mastery"], dependencies=[Depends(current_user)]
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def _target(view: ConceptView) -> tuple[int, int, str]:
    module_no, chapter_no = view.source_chapter
    return (module_no, chapter_no, view.name)


def _targets(views: list[ConceptView]) -> list[tuple[int, int, str]]:
    return [_target(v) for v in views]


@router.get("/summary")
async def get_summary(user: CurrentUser, session: Session) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    views = await service.eligible_concepts(session, user.id, completed)
    return service.summary(views, utcnow())


@router.get("/concepts")
async def get_concepts(user: CurrentUser, session: Session) -> list[dict[str, Any]]:
    completed = await completed_chapters(session, user.id)
    views = await service.eligible_concepts(session, user.id, completed)
    return service.concept_stats(views, utcnow())


async def top_up(
    targets: list[tuple[int, int, str]], llm_session_id: str | None
) -> None:
    """Generate one fresh question per concept so the next review has new material."""
    from quiz.quiz_service import quiz_service  # noqa: PLC0415

    try:
        async with session_factory()() as session:
            names = await service.concept_names_by_chapter(session)
            await session.rollback()
            with tracing_context(enabled=False if llm_session_id else None):
                generated = await quiz_service.generate_for_concepts(
                    targets, names, llm_session_id
                )
            await service.store_generated(session, generated)
            await session.commit()
    except Exception:
        logger.warning("Review top-up generation failed; provider details suppressed.")


@router.post("/review/start")
async def start_review(
    request: Request,
    background: BackgroundTasks,
    user: CurrentUser,
    session: Session,
) -> dict[str, Any]:
    from quiz.quiz_service import quiz_service  # noqa: PLC0415

    completed = await completed_chapters(session, user.id)
    now = utcnow()
    plan = await service.build_review(session, user.id, completed, now)
    items = list(plan.items)
    llm_session_id = session_id(request)

    if plan.needs_generation:
        names = await service.concept_names_by_chapter(session)
        await session.rollback()
        try:
            with tracing_context(enabled=False if llm_session_id else None):
                generated = await quiz_service.generate_for_concepts(
                    _targets(plan.needs_generation), names, llm_session_id
                )
        except CredentialStoreError:
            raise
        except Exception:
            logger.warning("Review generation failed; provider details suppressed.")
            generated = []
        by_name = {_target(v): v for v in plan.needs_generation}
        taken = {question.id for _, question in items}
        for question, name in await service.store_generated(session, generated):
            view = by_name.get((question.module_no, question.chapter_no, name))
            if view is None or question.id in taken or len(items) >= REVIEW_SIZE:
                continue
            taken.add(question.id)
            items.append((view, service.stored_question(question)))
        await session.commit()
        if not items:
            raise HTTPException(
                502, "Review generation failed. Check provider and study material."
            )

    if plan.needs_topup:
        background.add_task(top_up, _targets(plan.needs_topup), llm_session_id)

    return {
        "session_id": str(uuid4()),
        "total": len(items),
        "questions": [service.public_question(question) for _, question in items],
    }


@router.post("/review/submit")
async def submit_review(
    body: ReviewSubmit, user: CurrentUser, session: Session
) -> dict[str, Any]:
    try:
        answers = {UUID(key): value for key, value in body.answers.items()}
    except ValueError:
        raise HTTPException(422, "Answers must be keyed by question id.") from None

    completed = await completed_chapters(session, user.id)
    now = utcnow()
    results = await service.grade_review(
        session, user.id, completed, body.session_id, answers, now
    )
    await session.commit()
    views = await service.eligible_concepts(session, user.id, completed)

    correct = sum(1 for r in results if r.is_correct)
    return {
        "session_id": body.session_id,
        "score": f"{correct}/{len(results)}",
        "percentage": round(correct / len(results) * 100) if results else 0,
        "results": [
            {
                "question_id": str(r.question.id),
                "question": r.question.text,
                "options": r.question.options,
                "user_answer": r.user_answer,
                "correct_answer": r.question.correct_answer,
                "is_correct": r.is_correct,
                "explanation": r.question.explanation,
                "source": r.question.source,
                "concepts": [
                    {
                        "name": o.name,
                        "label": o.label,
                        "interval_days": o.state.interval_days,
                        "due_at": o.state.due_at.isoformat()
                        if o.state.due_at
                        else None,
                    }
                    for o in r.outcomes
                ],
            }
            for r in results
        ],
        "summary": service.summary(views, now),
    }
