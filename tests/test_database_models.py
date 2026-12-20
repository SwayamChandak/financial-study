"""Integration tests for relational ownership and progress persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory
from infrastructure.database.models import (
    ChapterCompletion,
    StudyProgress,
    User,
    UserSession,
)
from learning.service import (
    completed_chapters,
    get_position,
    has_completed_through,
    record_completion,
    set_position,
)


@pytest.mark.asyncio
async def test_user_owns_fresh_progress_record() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        user = User(username="learner", password_hash="x")
        session.add(user)
        await session.flush()

        progress = StudyProgress(user_id=user.id)
        session.add(progress)
        await session.commit()

        stored_progress = await session.scalar(
            select(StudyProgress).where(StudyProgress.user_id == user.id)
        )

    await engine.dispose()

    assert isinstance(user.id, UUID)
    assert stored_progress is not None
    assert stored_progress.current_module == 1
    assert stored_progress.current_chapter == 1


@pytest.mark.asyncio
async def test_usernames_and_session_tokens_are_unique() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        user = User(username="learner", password_hash="x")
        session.add(user)
        await session.commit()
        user_id = user.id

        session.add(User(username="learner", password_hash="y"))
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

        expires = datetime.now(UTC)
        session.add(UserSession(user_id=user_id, token_hash="t", expires_at=expires))
        session.add(UserSession(user_id=user_id, token_hash="t", expires_at=expires))
        with pytest.raises(IntegrityError):
            await session.commit()

    await engine.dispose()


@pytest.mark.asyncio
async def test_learning_service_tracks_position_and_completion_per_user() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        first = User(username="first", password_hash="x")
        second = User(username="second", password_hash="x")
        session.add_all([first, second])
        await session.commit()

        assert await get_position(session, first.id) == (1, 1)
        await set_position(session, first.id, 1, 7)
        await set_position(session, first.id, 2, 3)
        await record_completion(session, first.id, 1, 6)
        await record_completion(session, first.id, 1, 6)
        await record_completion(session, first.id, 1, 9)
        await session.commit()

        assert await get_position(session, first.id) == (2, 3)
        assert await get_position(session, second.id) == (1, 1)
        assert await completed_chapters(session, first.id) == [(1, 6), (1, 9)]
        assert await completed_chapters(session, second.id) == []
        rows = (await session.scalars(select(ChapterCompletion))).all()
        assert len(rows) == 2

    await engine.dispose()


def test_completing_a_later_chapter_implies_earlier_ones() -> None:
    completed = [(1, 9)]
    assert has_completed_through(completed, (1, 6))
    assert has_completed_through(completed, (1, 9))
    assert not has_completed_through(completed, (1, 10))
    assert not has_completed_through(completed, (2, 1))
    assert has_completed_through([(2, 1)], (1, 14))
    assert not has_completed_through([], (1, 1))
