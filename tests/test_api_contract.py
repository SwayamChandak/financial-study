"""Contract tests for the public FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path
from runpy import run_path
from types import ModuleType

import pytest
from conftest import UserSwitch
from fastapi.testclient import TestClient

from config.settings import settings
from frontend import server
from memory import memory_service

pytestmark = pytest.mark.usefixtures("signed_in")

client = TestClient(server.app)


def test_api_only_starts_without_static_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    server_file = tmp_path / "server.py"
    server_file.write_bytes(Path(server.__file__).read_bytes())
    monkeypatch.setattr(settings, "serve_static", False)

    app = run_path(str(server_file))["app"]
    with TestClient(app) as api:
        assert api.get("/openapi.json").status_code == 200
        assert api.get("/").status_code == 404


def test_static_mode_serves_ui_and_requires_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    server_file = tmp_path / "server.py"
    server_file.write_bytes(Path(server.__file__).read_bytes())
    monkeypatch.setattr(settings, "serve_static", True)

    with pytest.raises(RuntimeError, match="does not exist"):
        run_path(str(server_file))

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("Local UI", encoding="utf-8")
    app = run_path(str(server_file))["app"]
    with TestClient(app) as web:
        assert web.get("/").text == "Local UI"
        assert web.get("/openapi.json").status_code == 200


def empty_memory_prompt(limit: int, user_id: str | None = None) -> str:
    return ""


def ignore_memory(question: str, answer: str, user_id: str | None = None) -> None:
    return None


class FakeGraph:
    """Return a deterministic result for chat graph invocations."""

    def invoke(self, state: dict[str, object]) -> dict[str, str]:
        assert state["completed_chapters"] == []
        assert state["user_id"]
        return {"chatbot_response": f"reply: {state['user_input']}"}


def test_chat_request_and_response_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    graph_module = ModuleType("graph.graph_builder")
    graph_module.build_chat_graph = FakeGraph  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "graph.graph_builder", graph_module)
    monkeypatch.setattr(memory_service, "format_memory_for_prompt", empty_memory_prompt)
    monkeypatch.setattr(memory_service, "add_to_memory", ignore_memory)

    response = client.post("/api/chat", json={"query": "What is a bond?"})

    assert response.status_code == 200
    assert response.json() == {"response": "reply: What is a bond?"}


def test_quiz_generation_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    async def generate_quiz(
        *,
        count: int,
        llm_session_id: str | None = None,
        user_id: str | None = None,
        completed_chapters: list[tuple[int, int]] | None = None,
        concepts_by_chapter: dict[tuple[int, int], list[str]] | None = None,
    ) -> dict[str, object]:
        assert count == 2
        assert user_id
        assert completed_chapters == []
        return {
            "quiz_id": "quiz-1",
            "created_at": "2026-01-01T00:00:00+00:00",
            "total_questions": 1,
            "questions": [{"id": 1, "question": "Q?", "options": {"A": "A"}}],
        }

    monkeypatch.setattr("quiz.quiz_service.quiz_service.generate_quiz", generate_quiz)

    response = client.post("/api/quiz/generate", json={"count": 2})

    assert response.status_code == 200
    assert response.json()["quiz_id"] == "quiz-1"
    assert response.json()["total_questions"] == 1
    assert "correct_answer" not in response.json()["questions"][0]


def test_quiz_submission_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    async def submit_quiz(
        quiz_id: str, answers: dict[str, str], user_id: str | None = None,
    ) -> dict[str, object]:
        assert quiz_id == "quiz-1"
        assert answers == {"1": "A"}
        assert user_id
        return {
            "quiz_id": quiz_id,
            "score": "1/1",
            "percentage": 100,
            "results": [],
        }

    monkeypatch.setattr("quiz.quiz_service.quiz_service.submit_quiz", submit_quiz)

    response = client.post(
        "/api/quiz/submit",
        json={"quiz_id": "quiz-1", "answers": {"1": "A"}},
    )

    assert response.status_code == 200
    assert response.json() == {
        "quiz_id": "quiz-1",
        "score": "1/1",
        "percentage": 100,
        "results": [],
    }


def study_result(
    llm_session_id: str | None, user_id: str, module: int, chapter: int,
) -> dict[str, object]:
    return {
        "summary": f"Summary {module}.{chapter}",
        "current_module": module,
        "current_chapter": chapter + 1,
    }


def test_teach_start_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_run_study_graph", study_result)

    response = client.post("/api/teach/start")

    assert response.status_code == 200
    assert response.json() == {
        "summary": "Summary 1.1",
        "module": 1,
        "chapter": 1,
        "done": False,
    }


def test_teach_next_follows_the_learners_own_position(
    monkeypatch: pytest.MonkeyPatch, signed_in: UserSwitch,
) -> None:
    monkeypatch.setattr(server, "_run_study_graph", study_result)

    client.post("/api/teach/start")
    second = client.post("/api/teach/next")
    assert second.json() == {
        "summary": "Summary 1.2",
        "module": 1,
        "chapter": 2,
        "done": False,
    }
    assert client.get("/api/teach/progress").json() == {
        "module": 1,
        "chapter": 3,
        "completed": [[1, 1], [1, 2]],
    }

    signed_in.user = signed_in.other
    assert client.get("/api/teach/progress").json() == {
        "module": 1,
        "chapter": 1,
        "completed": [],
    }
    assert client.post("/api/teach/next").json()["chapter"] == 1


def test_teach_with_no_material_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def empty(
        llm_session_id: str | None, user_id: str, module: int, chapter: int,
    ) -> dict[str, object]:
        return {"summary": "", "current_module": module, "current_chapter": chapter}

    monkeypatch.setattr(server, "_run_study_graph", empty)

    response = client.post("/api/teach/next")

    assert response.json()["done"] is True
    assert client.get("/api/teach/progress").json()["completed"] == []


def test_restarting_teaching_keeps_completed_chapters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server, "_run_study_graph", study_result)

    client.post("/api/teach/start")
    client.post("/api/teach/next")
    client.post("/api/teach/start")

    progress = client.get("/api/teach/progress").json()
    assert progress["completed"] == [[1, 1], [1, 2]]
    assert (progress["module"], progress["chapter"]) == (1, 2)
