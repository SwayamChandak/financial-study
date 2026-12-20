"""Read and write a learner's teaching position and completed chapters."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.models import ChapterCompletion, StudyProgress

Chapter = tuple[int, int]


def has_completed_through(completed: Iterable[Chapter], required: Chapter) -> bool:
    """True when any completed chapter is *required* or later.

    Teaching is sequential, so completing a later chapter implies every earlier one.
    """
    return any(chapter >= required for chapter in completed)


async def get_position(session: AsyncSession, user_id: UUID) -> Chapter:
    """Return the next chapter to teach; Module 1, Chapter 1 by default."""
    progress = await session.scalar(
        select(StudyProgress).where(StudyProgress.user_id == user_id)
    )
    if progress is None:
        return (1, 1)
    return (progress.current_module, progress.current_chapter)


async def set_position(
    session: AsyncSession, user_id: UUID, module_no: int, chapter_no: int
) -> None:
    progress = await session.scalar(
        select(StudyProgress).where(StudyProgress.user_id == user_id)
    )
    if progress is None:
        session.add(
            StudyProgress(
                user_id=user_id, current_module=module_no, current_chapter=chapter_no
            )
        )
    else:
        progress.current_module = module_no
        progress.current_chapter = chapter_no


async def record_completion(
    session: AsyncSession, user_id: UUID, module_no: int, chapter_no: int
) -> None:
    """Remember that the learner was taught this chapter; repeats change nothing."""
    existing = await session.get(ChapterCompletion, (user_id, module_no, chapter_no))
    if existing is None:
        session.add(
            ChapterCompletion(
                user_id=user_id, module_no=module_no, chapter_no=chapter_no
            )
        )


async def completed_chapters(session: AsyncSession, user_id: UUID) -> list[Chapter]:
    rows = await session.execute(
        select(ChapterCompletion.module_no, ChapterCompletion.chapter_no)
        .where(ChapterCompletion.user_id == user_id)
        .order_by(ChapterCompletion.module_no, ChapterCompletion.chapter_no)
    )
    return [(module_no, chapter_no) for module_no, chapter_no in rows.all()]
