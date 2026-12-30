"""API tests for mastery summary, concepts, review, and quiz recording."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import UserSwitch
from fastapi.testclient import TestClient

from auth.deps import current_user
from frontend import server
from mastery import routes
from mastery.seed import seed

client = TestClient(server.app)

CONCEPTS: list[dict[str, Any]] = [
    {"module": 1, "name": "IPO", "chapters": [1]},
    {"module": 1, "name": "Stock exchange", "chapters": [1]},
]


def seed_concepts(switch: UserSwitch) -> None:
    async def run() -> None:
        await switch.ensure_tables()
        async with switch.factory() as session:
            await seed(session, CONCEPTS)

    asyncio.run(run())


def generated(targets: list[tuple[int, int, str]]) -> list[dict[str, Any]]:
    return [
        {
            "question": f"Which statement is true about {name}?",
            "options": {"A": "right", "B": "wrong", "C": "no", "D": "nope"},
            "correct_answer": "A",
            "explanation": f"{name} explained.",
            "source": f"Module {module_no}, Chapter {chapter_no}",
            "concepts": [name],
            "module_no": module_no,
            "chapter_no": chapter_no,
        }
        for module_no, chapter_no, name in targets
    ]


@pytest.fixture
def ready(signed_in: UserSwitch, monkeypatch: pytest.MonkeyPatch) -> UserSwitch:
    seed_concepts(signed_in)
    signed_in.grant((1, 1))

    async def generate_for_concepts(
        targets: list[tuple[int, int, str]],
        names: dict[tuple[int, int], list[str]],
        llm_session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        assert names == {(1, 1): ["IPO", "Stock exchange"]}
        return generated(targets)

    monkeypatch.setattr(
        "quiz.quiz_service.quiz_service.generate_for_concepts", generate_for_concepts
    )
    return signed_in


def test_summary_is_empty_until_a_chapter_is_completed(
    signed_in: UserSwitch,
) -> None:
    seed_concepts(signed_in)

    body = client.get("/api/mastery/summary").json()

    assert body["total"] == 0
    assert body["review_size"] == 0
    assert body["accuracy"] is None


def test_summary_and_concepts_cover_completed_chapters(ready: UserSwitch) -> None:
    summary = client.get("/api/mastery/summary").json()
    concepts = client.get("/api/mastery/concepts").json()

    assert summary["total"] == 2
    assert summary["new"] == 2
    assert summary["review_size"] == 2
    assert [c["name"] for c in concepts] == ["IPO", "Stock exchange"]
    assert all(c["label"] == "new" and c["attempts"] == 0 for c in concepts)
    assert all(c["remaining"] == [] for c in concepts)


def test_concepts_report_chapters_still_to_study(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def add_spanning() -> None:
        async with ready.factory() as session:
            await seed(
                session,
                [
                    *CONCEPTS,
                    {"module": 1, "name": "Market ecosystem", "chapters": [1, 3]},
                ],
            )

    asyncio.run(add_spanning())

    concepts = client.get("/api/mastery/concepts").json()
    ecosystem = next(c for c in concepts if c["name"] == "Market ecosystem")

    assert ecosystem["studied"] == [[1, 1]]
    assert ecosystem["remaining"] == [[1, 3]]


def test_mastery_requires_sign_in() -> None:
    server.app.dependency_overrides.pop(current_user, None)
    assert client.get("/api/mastery/summary").status_code == 401


def test_first_review_generates_questions_and_hides_answers(ready: UserSwitch) -> None:
    response = client.post("/api/mastery/review/start")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["session_id"]
    for question in body["questions"]:
        assert set(question) == {"id", "question", "options"}


def test_review_answers_update_mastery_and_are_not_counted_twice(
    ready: UserSwitch,
) -> None:
    started = client.post("/api/mastery/review/start").json()
    answers = {q["id"]: "A" for q in started["questions"]}
    payload = {"session_id": started["session_id"], "answers": answers}

    first = client.post("/api/mastery/review/submit", json=payload)
    again = client.post("/api/mastery/review/submit", json=payload)

    assert first.status_code == 200
    body = first.json()
    assert body["score"] == "2/2"
    assert body["percentage"] == 100
    assert body["summary"]["tracked"] == 2
    assert all(r["is_correct"] for r in body["results"])
    assert body["results"][0]["concepts"][0]["interval_days"] == 1
    assert again.status_code == 200
    concepts = client.get("/api/mastery/concepts").json()
    assert all(c["attempts"] == 1 for c in concepts)


def test_wrong_review_answer_marks_concept_weak(ready: UserSwitch) -> None:
    started = client.post("/api/mastery/review/start").json()
    answers = {q["id"]: "B" for q in started["questions"]}

    body = client.post(
        "/api/mastery/review/submit",
        json={"session_id": started["session_id"], "answers": answers},
    ).json()

    assert body["score"] == "0/2"
    assert body["summary"]["weak"] == 2
    assert body["results"][0]["correct_answer"] == "A"


def test_review_submit_rejects_malformed_question_ids(ready: UserSwitch) -> None:
    response = client.post(
        "/api/mastery/review/submit",
        json={"session_id": "s", "answers": {"not-a-uuid": "A"}},
    )

    assert response.status_code == 422


def test_failed_generation_with_nothing_stored_is_a_clear_error(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_args: object, **_kwargs: object) -> list[dict[str, Any]]:
        raise RuntimeError("provider down")

    monkeypatch.setattr("quiz.quiz_service.quiz_service.generate_for_concepts", broken)

    response = client.post("/api/mastery/review/start")

    assert response.status_code == 502
    assert "provider down" not in response.text


def test_review_with_no_eligible_concepts_is_empty(signed_in: UserSwitch) -> None:
    seed_concepts(signed_in)

    body = client.post("/api/mastery/review/start").json()

    assert body["total"] == 0
    assert body["questions"] == []


def test_repeat_review_reuses_stored_question_and_schedules_top_up(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = client.post("/api/mastery/review/start").json()
    client.post(
        "/api/mastery/review/submit",
        json={
            "session_id": first["session_id"],
            "answers": {q["id"]: "B" for q in first["questions"]},
        },
    )
    topped: list[list[tuple[int, int, str]]] = []

    async def top_up(
        targets: list[tuple[int, int, str]], llm_session_id: str | None
    ) -> None:
        topped.append(targets)

    monkeypatch.setattr(routes, "top_up", top_up)

    async def must_not_generate(*_args: object, **_kwargs: object) -> list[Any]:
        raise AssertionError("stored questions should be enough")

    monkeypatch.setattr(
        "quiz.quiz_service.quiz_service.generate_for_concepts", must_not_generate
    )
    # Wrong answers are due again tomorrow; jump the clock past that.
    monkeypatch.setattr(routes, "utcnow", lambda: datetime.now(UTC) + timedelta(days=2))

    second = client.post("/api/mastery/review/start").json()

    assert second["total"] == 2
    assert {q["id"] for q in second["questions"]} == {
        q["id"] for q in first["questions"]
    }
    assert sorted(t[2] for t in topped[0]) == ["IPO", "Stock exchange"]


def test_other_learners_do_not_share_state(ready: UserSwitch) -> None:
    started = client.post("/api/mastery/review/start").json()
    client.post(
        "/api/mastery/review/submit",
        json={
            "session_id": started["session_id"],
            "answers": {q["id"]: "A" for q in started["questions"]},
        },
    )

    ready.user = ready.other
    ready.grant((1, 1), user=ready.other)
    summary = client.get("/api/mastery/summary").json()

    assert summary["tracked"] == 0
    assert summary["new"] == 2


def quiz_result(correct: bool) -> dict[str, object]:
    return {
        "quiz_id": "quiz-1",
        "score": "1/1",
        "percentage": 100 if correct else 0,
        "results": [
            {
                "question_id": "1",
                "question": "What is an IPO?",
                "options": {"A": "x", "B": "y"},
                "user_answer": "A" if correct else "B",
                "correct_answer": "A",
                "is_correct": correct,
                "explanation": "e",
                "source": "Module 1, Chapter 1",
                "concepts": ["IPO"],
                "module_no": 1,
                "chapter_no": 1,
            }
        ],
    }


def test_graded_quiz_feeds_mastery_tracking(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def submit_quiz(
        quiz_id: str, answers: dict[str, str], user_id: str | None = None
    ) -> dict[str, object]:
        return quiz_result(False)

    monkeypatch.setattr("quiz.quiz_service.quiz_service.submit_quiz", submit_quiz)

    response = client.post(
        "/api/quiz/submit", json={"quiz_id": "quiz-1", "answers": {"1": "B"}}
    )
    client.post("/api/quiz/submit", json={"quiz_id": "quiz-1", "answers": {"1": "B"}})

    assert response.status_code == 200
    ipo = next(
        c for c in client.get("/api/mastery/concepts").json() if c["name"] == "IPO"
    )
    assert (ipo["attempts"], ipo["correct"], ipo["weak"]) == (1, 0, True)


def test_mastery_write_failure_never_hides_the_grade(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def submit_quiz(
        quiz_id: str, answers: dict[str, str], user_id: str | None = None
    ) -> dict[str, object]:
        return quiz_result(True)

    async def broken(*_args: object, **_kwargs: object) -> int:
        raise RuntimeError("database exploded")

    monkeypatch.setattr("quiz.quiz_service.quiz_service.submit_quiz", submit_quiz)
    monkeypatch.setattr(server.mastery_service, "record_quiz", broken)

    response = client.post(
        "/api/quiz/submit", json={"quiz_id": "quiz-1", "answers": {"1": "A"}}
    )

    assert response.status_code == 200
    assert response.json()["score"] == "1/1"


def test_quiz_generation_receives_the_concept_list(
    ready: UserSwitch, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    async def generate_quiz(
        *,
        count: int,
        llm_session_id: str | None = None,
        user_id: str | None = None,
        completed_chapters: list[tuple[int, int]] | None = None,
        concepts_by_chapter: dict[tuple[int, int], list[str]] | None = None,
    ) -> dict[str, object]:
        seen["concepts"] = concepts_by_chapter
        return {
            "quiz_id": "quiz-1",
            "created_at": "2026-01-01T00:00:00+00:00",
            "total_questions": 0,
            "questions": [],
        }

    monkeypatch.setattr("quiz.quiz_service.quiz_service.generate_quiz", generate_quiz)

    assert client.post("/api/quiz/generate", json={"count": 2}).status_code == 200
    assert seen["concepts"] == {(1, 1): ["IPO", "Stock exchange"]}
