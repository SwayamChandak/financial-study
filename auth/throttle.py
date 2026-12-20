"""Limit repeated failed sign-ins per username and client address."""

from __future__ import annotations

import asyncio
import logging
from functools import lru_cache

import redis

from config.settings import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client() -> redis.Redis:
    return redis.from_url(settings.redis_url, decode_responses=True)


def _key(username: str, address: str) -> str:
    return f"auth:fail:{username}:{address}"


def _blocked(username: str, address: str) -> bool:
    try:
        count = _client().get(_key(username, address))
    except redis.RedisError:
        logger.warning("Redis unavailable; sign-in throttling is disabled.")
        return False
    return count is not None and int(str(count)) >= settings.auth_login_max_failures


def _record_failure(username: str, address: str) -> None:
    try:
        pipe = _client().pipeline()  # pyright: ignore[reportUnknownMemberType]
        pipe.incr(_key(username, address))
        pipe.expire(_key(username, address), settings.auth_login_window_seconds)
        pipe.execute()
    except redis.RedisError:
        logger.warning("Redis unavailable; sign-in throttling is disabled.")


def _clear(username: str, address: str) -> None:
    try:
        _client().delete(_key(username, address))
    except redis.RedisError:
        logger.warning("Redis unavailable; sign-in throttling is disabled.")


async def is_blocked(username: str, address: str) -> bool:
    return await asyncio.to_thread(_blocked, username, address)


async def record_failure(username: str, address: str) -> None:
    await asyncio.to_thread(_record_failure, username, address)


async def clear_failures(username: str, address: str) -> None:
    await asyncio.to_thread(_clear, username, address)
