from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from graph.chat_nodes import (
    condense_query_node,
    rag_lookup_node,
    validate_response_node,
)
from graph.state import StudyState
from graph.structured import (
    BinaryDecision,
    RelevantChunks,
    binary_fallback,
    invoke_structured,
    relevant_chunks_fallback,
)


def test_structured_gate_fallback_accepts_only_an_affirmative_first_token() -> None:
    no_with_later_yes = FakeListChatModel(responses=["NO but YES appears later"])
    affirmative = FakeListChatModel(responses=["PASS, with explanation"])
    unknown = FakeListChatModel(responses=["YES-ish"])

    assert invoke_structured(
        no_with_later_yes, [], BinaryDecision, binary_fallback
    ).decision is False
    assert invoke_structured(affirmative, [], BinaryDecision, binary_fallback).decision
    assert (
        invoke_structured(unknown, [], BinaryDecision, binary_fallback).decision
        is False
    )


def test_chunk_grading_filters_candidates_and_cites_used_pages() -> None:
    responses = iter(
        [
            BinaryDecision(decision=True),
            RelevantChunks(relevant_indices=[2, 1, 80]),
            SimpleNamespace(text="Answer from the relevant pages."),
        ]
    )

    class FakeLLM:
        def with_structured_output(self, _schema: type) -> FakeLLM:
            return self

        def invoke(self, _messages: list[object]) -> object:
            return next(responses)

    docs = [
        Document(
            page_content="unrelated",
            metadata={
                "module_no": 2,
                "chapter_no": 3,
                "page_number": 2,
                "source_path": "C:/book.pdf",
            },
        ),
        Document(
            page_content="relevant first",
            metadata={
                "module_no": 2,
                "chapter_no": 3,
                "page_number": 7,
                "source_path": "C:/book.pdf",
            },
        ),
        Document(
            page_content="relevant second",
            metadata={
                "module_no": 2,
                "chapter_no": 3,
                "page_number": 9,
                "source_path": "C:/book.pdf",
            },
        ),
    ]
    state = cast(
        StudyState,
        {"user_input": "What is this?", "memory_context": ""},
    )
    with (
        patch("graph.chat_nodes.get_chat_model", return_value=FakeLLM()),
        patch("graph.chat_nodes.search_seen_chunks", return_value=docs) as search,
        patch("graph.chat_nodes.settings.rag_candidate_k", 3),
        patch("graph.chat_nodes.settings.rag_top_k", 2),
    ):
        result = rag_lookup_node(state)

    search.assert_called_once_with("What is this?", top_k=3)
    assert result.get("rag_relevant_indices") == [1, 2]
    assert "Module 2, Chapter 3, Page 7" in result["chatbot_response"]
    assert "Module 2, Chapter 3, Page 9" in result["chatbot_response"]
    assert "Page 2" not in result["chatbot_response"]


def test_query_condensing_skips_llm_without_memory() -> None:
    state = cast(
        StudyState,
        {"user_input": "And what about bonds?", "memory_context": ""},
    )
    with patch(
        "graph.chat_nodes.get_chat_model",
        side_effect=AssertionError("LLM must not be called without memory"),
    ):
        result = condense_query_node(state)

    assert result.get("standalone_query") == state["user_input"]


def test_unstructured_chunk_grading_fallback_finds_no_evidence() -> None:
    assert relevant_chunks_fallback("YES").relevant_indices == []


def test_validation_retries_using_the_standalone_query() -> None:
    class FakeLLM:
        def with_structured_output(self, _schema: type) -> FakeLLM:
            return self

        def invoke(self, _messages: list[object]) -> BinaryDecision:
            return BinaryDecision(decision=False)

    state = cast(
        StudyState,
        {
            "user_input": "And what about bonds?",
            "standalone_query": "What are the risks of bonds?",
            "chatbot_response": "Short",
            "rag_retry_count": 0,
        },
    )
    with patch("graph.chat_nodes.get_chat_model", return_value=FakeLLM()):
        result = validate_response_node(state)

    assert result["rag_retry_count"] == 1
    assert result["rag_search_query"] == "What are the risks of bonds?"
