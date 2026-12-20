"""Shared request-scoped database session dependency."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from config.settings import settings
from infrastructure.database.connection import (
    create_database_engine,
    create_session_factory,
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory for the configured database."""
    return create_session_factory(create_database_engine(settings.database_url))


async def database_session() -> AsyncIterator[AsyncSession]:
    """Yield a session, mapping connection failures to a 503 response."""
    try:
        async with session_factory()() as session:
            yield session
    except (SQLAlchemyError, OSError):
        logger.exception("Database operation failed")
        raise HTTPException(503, "The database is unavailable.") from None


Session = Annotated[AsyncSession, Depends(database_session)]
