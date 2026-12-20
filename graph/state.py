"""
Graph state — shared data passed between nodes in the study and chatbot pipelines.
"""

from __future__ import annotations

from typing import Any, NotRequired

from langchain_core.documents import Document
from langchain_core.messages import AnyMessage
from typing_extensions import TypedDict


class StudyState(TypedDict):
    llm_session_id: NotRequired[str | None]
    # Present for signed-in learners: position and completed chapters come from
    # the database instead of the shared Redis/Qdrant state used by the CLI.
    user_id: NotRequired[str | None]
    completed_chapters: NotRequired[list[tuple[int, int]]]
    # Study pipeline
    current_module: int
    current_chapter: int
    chunks: list[Document]
    point_ids: list[Any]  # Qdrant point IDs (str or int UUIDs)
    total_chars: int
    summary: str

    # Chatbot
    messages: list[AnyMessage]
    user_input: str
    guardrail_flagged: bool
    chatbot_response: str
    validation_passed: bool
    rag_retry_count: int
    rag_search_query: str
    evidence_found: bool
    memory_context: str
    standalone_query: NotRequired[str]
    # RAG diagnostics retained for citation and focused evaluation.
    rag_relevant_indices: NotRequired[list[int]]
    rag_citations: NotRequired[list[str]]

    # Study summary validation
    summary_retry_count: int
    summary_validation_passed: bool
