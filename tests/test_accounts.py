"""Registration, sign-in, sessions, throttling, and protected routes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from auth import throttle
from auth.deps import COOKIE_NAME
from auth.passwords import hash_password, verify_password
from config.settings import settings
from frontend import server
from infrastructure.database.base import Base
from infrastructure.database.connection import create_session_factory
from infrastructure.database.session import database_session

PASSWORD = "correct horse battery"


class FakePipeline:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis = redis
        self.keys: list[str] = []

    def incr(self, key: str) -> None:
        self.keys.append(key)

    def expire(self, key: str, seconds: int) -> None:
        return None

    def execute(self) -> None:
        for key in self.keys:
            self.redis.values[key] = self.redis.values.get(key, 0) + 1


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def get(self, key: str) -> int | None:
        return self.values.get(key)

    def delete(self, key: str) -> None:
        self.values.pop(key, None)

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = create_session_factory(engine)
    created = False

    async def session_override() -> AsyncIterator[AsyncSession]:
        nonlocal created
        if not created:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            created = True
        async with factory() as session:
            yield session

    fake = FakeRedis()
    monkeypatch.setattr(throttle, "_client", lambda: fake)
    server.app.dependency_overrides[database_session] = session_override
    with TestClient(server.app) as http:
        yield http
    server.app.dependency_overrides.pop(database_session, None)
    if created:
        asyncio.run(engine.dispose())


def register(api: TestClient, username: str = "Asha_01") -> None:
    response = api.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text


def test_register_signs_in_with_an_httponly_session_cookie(api: TestClient) -> None:
    response = api.post(
        "/api/auth/register", json={"username": "Asha_01", "password": PASSWORD}
    )

    assert response.status_code == 201
    assert response.json() == {"username": "asha_01"}
    cookie = response.headers["set-cookie"].lower()
    assert f"{COOKIE_NAME}=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert response.headers["cache-control"] == "no-store"
    assert api.get("/api/auth/me").json()["username"] == "asha_01"


def test_usernames_are_unique_ignoring_case(api: TestClient) -> None:
    register(api, "Asha_01")

    response = api.post(
        "/api/auth/register", json={"username": "ASHA_01", "password": PASSWORD}
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("username", "password"),
    [("ab", PASSWORD), ("has space", PASSWORD), ("valid_name", "short")],
)
def test_invalid_credentials_are_rejected_without_echoing_the_password(
    api: TestClient, username: str, password: str
) -> None:
    response = api.post(
        "/api/auth/register", json={"username": username, "password": password}
    )

    assert response.status_code == 422
    assert response.json() == {"error": "Check the username and password format."}


def test_login_logout_and_session_invalidation(api: TestClient) -> None:
    register(api)
    api.post("/api/auth/logout")
    assert api.get("/api/auth/me").status_code == 401

    wrong = api.post(
        "/api/auth/login", json={"username": "asha_01", "password": "wrong-password"}
    )
    missing = api.post(
        "/api/auth/login", json={"username": "nobody_x", "password": PASSWORD}
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()

    ok = api.post(
        "/api/auth/login", json={"username": "ASHA_01", "password": PASSWORD}
    )
    assert ok.status_code == 200
    token = api.cookies[COOKIE_NAME]
    assert api.get("/api/auth/me").status_code == 200

    assert api.post("/api/auth/logout").status_code == 204
    api.cookies.set(COOKIE_NAME, token)
    assert api.get("/api/auth/me").status_code == 401


def test_repeated_failures_lock_out_the_username_and_address(
    api: TestClient,
) -> None:
    register(api)
    api.post("/api/auth/logout")

    for _ in range(settings.auth_login_max_failures):
        bad = api.post(
            "/api/auth/login",
            json={"username": "asha_01", "password": "wrong-password"},
        )
        assert bad.status_code == 401

    locked = api.post(
        "/api/auth/login", json={"username": "asha_01", "password": PASSWORD}
    )
    assert locked.status_code == 429


def test_expired_sessions_are_rejected(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "auth_session_ttl_seconds", -10)
    register(api)

    assert api.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/auth/me"),
        ("get", "/api/llm/providers"),
        ("get", "/api/llm/config"),
        ("get", "/api/market/watchlist"),
        ("get", "/api/market/chart/RELIANCE.NS"),
        ("get", "/api/teach/progress"),
        ("post", "/api/chat"),
        ("post", "/api/quiz/generate"),
        ("post", "/api/quiz/submit"),
        ("post", "/api/teach/start"),
        ("post", "/api/teach/next"),
    ],
)
def test_every_api_route_requires_sign_in(
    api: TestClient, method: str, path: str
) -> None:
    response = getattr(api, method)(path)

    assert response.status_code == 401


def test_cross_site_writes_with_a_valid_cookie_are_refused(api: TestClient) -> None:
    register(api)

    response = api.post(
        "/api/teach/start", headers={"Origin": "https://evil.example"}
    )

    assert response.status_code == 403


def test_passwords_are_salted_and_verified() -> None:
    first = hash_password(PASSWORD)
    second = hash_password(PASSWORD)

    assert first != second
    assert PASSWORD not in first
    assert verify_password(PASSWORD, first)
    assert not verify_password("another password", first)
    assert not verify_password(PASSWORD, "not-a-hash")
