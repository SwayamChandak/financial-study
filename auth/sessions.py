"""Login session storage; the database keeps only a digest of each token."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import settings
from infrastructure.database.models import User, UserSession


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def create_session(session: AsyncSession, user_id: UUID) -> str:
    """Store a new session for *user_id* and return the secret cookie value."""
    token = secrets.token_urlsafe(32)
    session.add(
        UserSession(
            user_id=user_id,
            token_hash=digest(token),
            expires_at=datetime.now(UTC)
            + timedelta(seconds=settings.auth_session_ttl_seconds),
        )
    )
    await session.commit()
    return token


async def user_for_token(session: AsyncSession, token: str) -> User | None:
    """Return the user owning an unexpired session token, if any."""
    row = (
        await session.execute(
            select(User, UserSession.expires_at)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == digest(token))
        )
    ).first()
    if row is None:
        return None
    user, expires_at = row
    if _aware(expires_at) <= datetime.now(UTC):
        return None
    return user


async def delete_session(session: AsyncSession, token: str) -> None:
    await session.execute(
        delete(UserSession).where(UserSession.token_hash == digest(token))
    )
    await session.commit()
