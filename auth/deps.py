"""FastAPI dependency that resolves the signed-in learner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from auth.origin import check_origin
from auth.sessions import user_for_token
from infrastructure.database.session import Session

COOKIE_NAME = "ds_session"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class AuthUser:
    id: UUID
    username: str


async def current_user(request: Request, session: Session) -> AuthUser:
    """Require a valid session cookie, and a same-site origin for writes."""
    if request.method not in _SAFE_METHODS:
        check_origin(request)
    token = request.cookies.get(COOKIE_NAME)
    user = await user_for_token(session, token) if token else None
    learner = AuthUser(id=user.id, username=user.username) if user else None
    # Free the pooled connection before slow LLM calls reuse this session.
    await session.rollback()
    if learner is None:
        raise HTTPException(401, "Sign in to continue.")
    return learner


CurrentUser = Annotated[AuthUser, Depends(current_user)]
