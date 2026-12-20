"""Shared fixtures for API tests that need a signed-in learner and a database."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from auth.deps import AuthUser, current_user
from frontend import server
from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory
from infrastructure.database.models import User
from infrastructure.database.session import database_session
from learning.service import record_completion

TEST_USER = AuthUser(
    id=UUID("11111111-1111-4111-8111-111111111111"), username="tester"
)
OTHER_USER = AuthUser(
    id=UUID("22222222-2222-4222-8222-222222222222"), username="other"
)


class UserSwitch:
    """Choose which learner the overridden ``current_user`` returns."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.primary = TEST_USER
        self.other = OTHER_USER
        self.user = TEST_USER
        self.engine = engine
        self.factory = create_session_factory(engine)
        self.created = False

    async def ensure_tables(self) -> None:
        if not self.created:
            async with self.engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with self.factory() as session:
                for user in (self.primary, self.other):
                    session.add(
                        User(id=user.id, username=user.username, password_hash="x")
                    )
                await session.commit()
            self.created = True

    async def teardown(self) -> None:
        if os.environ.get("TEST_DATABASE_URL"):
            async with self.engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)
        await self.engine.dispose()

    def grant(self, *chapters: tuple[int, int], user: AuthUser | None = None) -> None:
        """Mark chapters as completed for a learner (default: the current one)."""

        async def run() -> None:
            await self.ensure_tables()
            async with self.factory() as session:
                for module_no, chapter_no in chapters:
                    await record_completion(
                        session, (user or self.user).id, module_no, chapter_no
                    )
                await session.commit()

        asyncio.run(run())


@pytest.fixture
def signed_in() -> Iterator[UserSwitch]:
    """Sign every request in as ``TEST_USER`` with an in-memory SQLite database."""
    url = os.environ.get("TEST_DATABASE_URL")
    engine = (
        create_async_engine(url, poolclass=NullPool)
        if url
        else create_async_engine("sqlite+aiosqlite:///:memory:")
    )
    switch = UserSwitch(engine)

    async def session_override() -> AsyncIterator[AsyncSession]:
        await switch.ensure_tables()
        async with switch.factory() as session:
            yield session

    async def user_override() -> AuthUser:
        return switch.user

    server.app.dependency_overrides[current_user] = user_override
    server.app.dependency_overrides[database_session] = session_override
    yield switch
    server.app.dependency_overrides.pop(current_user, None)
    server.app.dependency_overrides.pop(database_session, None)
    if switch.created:
        asyncio.run(switch.teardown())
