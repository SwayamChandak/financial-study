"""Registration, sign-in, sign-out, and current-user endpoints."""

from __future__ import annotations

import asyncio
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from auth.deps import COOKIE_NAME, AuthUser, current_user
from auth.origin import check_origin
from auth.passwords import dummy_hash, hash_password, verify_password
from auth.sessions import create_session, delete_session
from auth.throttle import clear_failures, is_blocked, record_failure
from config.settings import settings
from infrastructure.database.models import User
from infrastructure.database.session import Session

router = APIRouter(prefix="/api/auth", tags=["Accounts"])
USERNAME = re.compile(r"^[A-Za-z0-9_]{3,32}$")


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        value = value.strip()
        if not USERNAME.fullmatch(value):
            raise ValueError("invalid username")
        return value.lower()


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.auth_session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
async def register(
    credentials: Credentials,
    request: Request,
    response: Response,
    session: Session,
) -> dict[str, str]:
    check_origin(request)
    password_hash = await asyncio.to_thread(hash_password, credentials.password)
    user = User(username=credentials.username, password_hash=password_hash)
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "That username is already taken.") from None
    _set_cookie(request, response, await create_session(session, user.id))
    return {"username": user.username}


@router.post("/login")
async def login(
    credentials: Credentials,
    request: Request,
    response: Response,
    session: Session,
) -> dict[str, str]:
    check_origin(request)
    address = _address(request)
    if await is_blocked(credentials.username, address):
        raise HTTPException(429, "Too many failed attempts. Try again later.")
    user = await session.scalar(
        select(User).where(User.username == credentials.username)
    )
    verified = await asyncio.to_thread(
        verify_password,
        credentials.password,
        user.password_hash if user else dummy_hash(),
    )
    if user is None or not verified:
        await record_failure(credentials.username, address)
        raise HTTPException(401, "Incorrect username or password.")
    await clear_failures(credentials.username, address)
    _set_cookie(request, response, await create_session(session, user.id))
    return {"username": user.username}


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, session: Session) -> None:
    check_origin(request)
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await delete_session(session, token)
    response.delete_cookie(
        COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"


@router.get("/me")
async def me(user: Annotated[AuthUser, Depends(current_user)]) -> dict[str, str]:
    return {"id": str(user.id), "username": user.username}
