"""Per-learner memory, retrieval filters, graph modes, and quiz ownership."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import Mock, patch

import pytest
from langchain_core.documents import Document

from graph import study_nodes
from graph.chat_nodes import rag_lookup_node
from graph.state import StudyState
from ingestion import store
from memory.chat_memory import MemoryService, memory_key
from quiz.quiz_service import QuizNotFoundError, QuizService


class FakePipeline:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis = redis
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def lpush(self, key: str, value: str) -> None:
        self.calls.append(("lpush", (key, value)))

    def expire(self, key: str, seconds: int) -> None:
        return None

    def execute(self) -> None:
        for name, (key, value) in self.calls:
            assert name == "lpush"
            self.redis.lists.setdefault(key, []).insert(0, value)


class FakeRedis:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self)

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def lrange(self, key: str, start: int, stop: int) -> list[str]:
        items = self.lists.get(key, [])
        return items[start : None if stop == -1 else stop + 1]


def memory_with(redis: FakeRedis) -> MemoryService:
    service = MemoryService(redis_url="redis://127.0.0.1:1")
    service._redis = cast(Any, redis)
    return service


def test_chat_memory_is_stored_under_each_learners_own_key() -> None:
    redis = FakeRedis()
    service = memory_with(redis)

    service.add_to_memory("What is a bond?", "Debt.", user_id="alice")
    service.add_to_memory("What is a stock?", "Equity.", user_id="bob")
    service.add_to_memory("shared", "cli")

    assert set(redis.lists) == {
        "chat:memory:alice",
        "chat:memory:bob",
        "chat:memory",
    }
    alice = service.format_memory_for_prompt(user_id="alice")
    assert "What is a bond?" in alice
    assert "What is a stock?" not in alice
    assert memory_key(None) == "chat:memory"
    assert memory_key("alice") == "chat:memory:alice"


def test_search_chunks_refuses_to_search_when_no_chapter_is_allowed() -> None:
    with patch.object(store, "_search", side_effect=AssertionError("no search")):
        assert store.search_chunks("bonds", chapters=[]) == []


def test_search_chunks_builds_chapter_and_module_filters() -> None:
    with patch.object(store, "_search", return_value=[]) as search:
        store.search_chunks("bonds", 4, chapters=[(1, 6), (2, 18)], modules=[1, 2])
        store.search_chunks("bonds", 4, modules=[1, 2])
        store.search_chunks("bonds", 4)

    chapters_and_modules, modules_only, unrestricted = (
        call.args[2] for call in search.call_args_list
    )
    assert len(chapters_and_modules.must) == 2
    pairs = chapters_and_modules.must[1].should
    assert [
        (inner.must[0].match.value, inner.must[1].match.value) for inner in pairs
    ] == [(1, 6), (2, 18)]
    assert modules_only.must[0].match.any == [1, 2]
    assert unrestricted is None


def chunk(text: str, chunk_index: int) -> Document:
    return Document(
        page_content=text,
        metadata={"module_no": 1, "chapter_no": 6, "chunk_index": chunk_index},
    )


def test_study_nodes_use_the_learners_position_and_skip_shared_state() -> None:
    state = cast(
        StudyState,
        {
            "user_id": "alice",
            "current_module": 1,
            "current_chapter": 6,
            "chunks": [],
            "point_ids": [],
        },
    )
    fetched: list[tuple[int, int]] = []

    def fetch(module: int, chapter: int) -> tuple[list[Document], list[str]]:
        fetched.append((module, chapter))
        if chapter in {6, 7}:
            return [chunk("x" * 40, 0)], ["p"]
        return [], []

    shared = AssertionError("signed-in learners must not touch shared state")
    with (
        patch.object(study_nodes, "fetch_all_chunks", fetch),
        patch.object(study_nodes, "keys_exist", side_effect=shared),
        patch.object(study_nodes, "mark_chunks_seen", side_effect=shared),
        patch.object(study_nodes, "set_current_module", side_effect=shared),
        patch.object(study_nodes, "set_current_chapter", side_effect=shared),
    ):
        loaded = study_nodes.filter_by_memory(state)
        advanced = study_nodes.update_progress(loaded)

    assert (loaded["current_module"], loaded["current_chapter"]) == (1, 6)
    assert fetched == [(1, 6), (1, 7)]
    assert (advanced["current_module"], advanced["current_chapter"]) == (1, 7)


def test_study_nodes_move_to_the_next_module_after_the_last_chapter() -> None:
    state = cast(
        StudyState,
        {
            "user_id": "alice",
            "current_module": 1,
            "current_chapter": 14,
            "chunks": [chunk("x", 0)],
            "point_ids": ["p"],
        },
    )
    with patch.object(study_nodes, "fetch_all_chunks", lambda *_: ([], [])):
        advanced = study_nodes.update_progress(state)

    assert (advanced["current_module"], advanced["current_chapter"]) == (2, 1)


def test_chat_answers_only_from_the_learners_completed_chapters() -> None:
    state = cast(
        StudyState,
        {
            "user_input": "What is a limit order?",
            "memory_context": "",
            "completed_chapters": [(1, 6), (1, 9)],
        },
    )
    llm = Mock()
    llm.invoke.return_value.text = "A limit order sets a price."
    with (
        patch("graph.chat_nodes.get_chat_model", return_value=llm),
        patch(
            "graph.chat_nodes.invoke_structured",
            return_value=Mock(decision=True, relevant_indices=[0]),
        ),
        patch(
            "graph.chat_nodes.search_chunks",
            return_value=[
                Document(
                    page_content="Limit orders",
                    metadata={"module_no": 1, "chapter_no": 9, "page_number": 3},
                )
            ],
        ) as search,
        patch(
            "graph.chat_nodes.search_seen_chunks",
            side_effect=AssertionError("must not use the shared seen flag"),
        ),
    ):
        result = rag_lookup_node(state)

    assert search.call_args.kwargs["chapters"] == [(1, 6), (1, 9)]
    assert "Module 1, Chapter 9" in result["chatbot_response"]


def test_chat_asks_new_learners_to_study_first_without_calling_the_llm() -> None:
    state = cast(
        StudyState,
        {
            "user_input": "What is a bond?",
            "memory_context": "",
            "completed_chapters": [],
        },
    )
    with patch(
        "graph.chat_nodes.get_chat_model", side_effect=AssertionError("no LLM call")
    ):
        result = rag_lookup_node(state)

    assert "haven't studied" in result["chatbot_response"]
    assert result["evidence_found"] is False


@pytest.mark.asyncio
async def test_quizzes_can_only_be_graded_by_their_owner() -> None:
    service = QuizService()
    quiz = {
        "quiz_id": "q1",
        "user_id": "alice",
        "questions": [
            {"id": 1, "question": "Q", "options": {"A": "x"}, "correct_answer": "A"}
        ],
    }
    with patch.object(service, "get_quiz", return_value=quiz):
        graded = await service.submit_quiz("q1", {"1": "A"}, user_id="alice")
        with pytest.raises(QuizNotFoundError):
            await service.submit_quiz("q1", {"1": "A"}, user_id="mallory")

    assert graded["score"] == "1/1"
