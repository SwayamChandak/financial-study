"""Focused tests for RAG configuration defaults and environment parsing."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config.settings import Settings


def test_rag_defaults_enable_existing_pipeline_and_disable_reranker() -> None:
    config = Settings.model_validate({})

    assert config.rag_top_k == 5
    assert config.rag_candidate_k == 20
    assert config.rag_grade_chunks is True
    assert config.rag_hybrid is True
    assert config.rag_query_condensation_enabled is True
    assert config.rag_rerank is False
    assert Settings.model_fields["qdrant_collection"].default == "zerodha-varsity-v2"
    assert (
        Settings.model_fields["rag_sparse_collection"].default
        == "zerodha-varsity-v2-sparse"
    )


def test_rag_settings_parse_environment_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_HYBRID", "false")
    monkeypatch.setenv("RAG_GRADE_CHUNKS", "false")
    monkeypatch.setenv("RAG_RERANK", "true")
    monkeypatch.setenv("RAG_QUERY_CONDENSATION_ENABLED", "false")
    monkeypatch.setenv("RAG_CANDIDATE_K", "32")
    monkeypatch.setenv("RAG_SPARSE_COLLECTION", "sparse-test")

    config = Settings()

    assert config.rag_hybrid is False
    assert config.rag_grade_chunks is False
    assert config.rag_rerank is True
    assert config.rag_query_condensation_enabled is False
    assert config.rag_candidate_k == 32
    assert config.rag_sparse_collection == "sparse-test"


def test_rag_settings_reject_invalid_bounds() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"rag_top_k": 0})

    with pytest.raises(ValidationError):
        Settings.model_validate({"rag_candidate_k": 0})
