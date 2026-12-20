"""Embedding model configuration and the collection model guard."""

from __future__ import annotations

import pytest
from langchain_core.embeddings import FakeEmbeddings
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from ingestion import embedder, store


def test_get_embedder_uses_configured_model_and_bge_query_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeHuggingFace:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(embedder, "HuggingFaceEmbeddings", FakeHuggingFace)
    monkeypatch.setattr(embedder.settings, "embedding_model_name", "BAAI/bge-small-en-v1.5")
    monkeypatch.setattr(embedder.settings, "embedding_normalize", True)

    embedder._load.cache_clear()
    embedder.get_embedder()
    embedder._load.cache_clear()

    assert captured["model_name"] == "BAAI/bge-small-en-v1.5"
    assert captured["encode_kwargs"] == {"normalize_embeddings": True}
    assert captured["query_encode_kwargs"] == {
        "normalize_embeddings": True,
        "prompt": embedder.BGE_QUERY_PROMPT,
    }


def _guarded_store(monkeypatch: pytest.MonkeyPatch, client: QdrantClient, model: str) -> None:
    monkeypatch.setattr(store, "_get_client", lambda: client)
    monkeypatch.setattr(store, "get_embedder", lambda: FakeEmbeddings(size=384))
    monkeypatch.setattr(store.settings, "qdrant_collection", "guard-test")
    monkeypatch.setattr(store.settings, "embedding_model_name", model)


def test_get_vector_store_records_model_on_create_and_accepts_same_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = QdrantClient(":memory:")
    _guarded_store(monkeypatch, client, "BAAI/bge-small-en-v1.5")

    store.get_vector_store()
    store.get_vector_store()

    metadata = client.get_collection("guard-test").config.metadata
    assert metadata == {"embedding_model": "BAAI/bge-small-en-v1.5"}


def test_get_vector_store_refuses_collection_embedded_by_another_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = QdrantClient(":memory:")
    _guarded_store(monkeypatch, client, "BAAI/bge-small-en-v1.5")
    store.get_vector_store()

    monkeypatch.setattr(store.settings, "embedding_model_name", "sentence-transformers/all-MiniLM-L12-v2")

    with pytest.raises(RuntimeError, match="ingestion.reembed"):
        store.get_vector_store()


def test_get_vector_store_refuses_collection_without_recorded_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = QdrantClient(":memory:")
    client.create_collection(
        collection_name="guard-test",
        vectors_config=VectorParams(size=384, distance=Distance.COSINE),
    )
    _guarded_store(monkeypatch, client, "BAAI/bge-small-en-v1.5")

    with pytest.raises(RuntimeError, match="None"):
        store.get_vector_store()
