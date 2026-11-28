"""Focused tests for sparse retrieval and reciprocal-rank fusion."""

from __future__ import annotations

from types import SimpleNamespace

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from pytest import MonkeyPatch
from qdrant_client import QdrantClient

from ingestion import store


class _FakeStore:
    def __init__(self, documents: list[Document]) -> None:
        self.documents = documents
        self.query_filter: object | None = None

    def similarity_search_with_score(
        self,
        *,
        query: str,
        k: int,
        filter: object,
    ) -> list[tuple[Document, float]]:
        assert query == "dividend tax"
        assert k == 3
        self.query_filter = filter
        return [
            (document, 1.0 - index * 0.01)
            for index, document in enumerate(self.documents)
        ]


class _FakeClient:
    def __init__(self, sparse_documents: list[Document]) -> None:
        self.sparse_documents = sparse_documents
        self.query_filter: object | None = None

    def collection_exists(self, _collection_name: str) -> bool:
        return True

    def query_points(self, **kwargs: object) -> SimpleNamespace:
        self.query_filter = kwargs["query_filter"]
        points = [
            SimpleNamespace(
                payload={
                    "page_content": document.page_content,
                    "metadata": document.metadata,
                }
            )
            for document in self.sparse_documents
        ]
        return SimpleNamespace(points=points)


def _doc(text: str, chunk_index: int) -> Document:
    return Document(
        page_content=text,
        metadata={"source_path": "chapter.pdf", "chunk_index": chunk_index},
    )


def test_search_seen_chunks_fuses_dense_and_sparse_ranks_with_rrf(
    monkeypatch: MonkeyPatch,
) -> None:
    dense_only = _doc("dense result", 1)
    shared = _doc("both dense and sparse", 2)
    sparse_only = _doc("sparse result", 3)
    fake_store = _FakeStore([dense_only, shared])
    fake_client = _FakeClient([sparse_only, shared])
    monkeypatch.setattr(store, "get_vector_store", lambda: fake_store)
    monkeypatch.setattr(store, "_get_client", lambda: fake_client)
    monkeypatch.setattr(store.settings, "rag_candidate_k", 3)
    monkeypatch.setattr(store.settings, "rag_hybrid", True)
    monkeypatch.setattr(store.settings, "rag_rerank", False)

    results = store.search_seen_chunks("dividend tax", top_k=3)

    assert [document.metadata["chunk_index"] for document in results] == [2, 1, 3]
    assert fake_store.query_filter is not None
    assert fake_client.query_filter is not None


def test_search_seen_chunks_skips_sparse_search_when_hybrid_is_disabled(
    monkeypatch: MonkeyPatch,
) -> None:
    dense = _doc("dense result", 1)
    fake_store = _FakeStore([dense])
    monkeypatch.setattr(store, "get_vector_store", lambda: fake_store)
    monkeypatch.setattr(store.settings, "rag_candidate_k", 3)
    monkeypatch.setattr(store.settings, "rag_hybrid", False)

    assert store.search_seen_chunks("dividend tax", top_k=2) == [dense]


def test_search_seen_chunks_returns_empty_for_non_positive_top_k() -> None:
    assert store.search_seen_chunks("anything", top_k=0) == []


def test_ingestion_and_study_progress_update_both_qdrant_collections(
    monkeypatch: MonkeyPatch,
) -> None:
    class FakeEmbeddings(Embeddings):
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[1.0] + [0.0] * 383 for _ in texts]

        def embed_query(self, text: str) -> list[float]:
            return [1.0] + [0.0] * 383

    client = QdrantClient(":memory:")
    monkeypatch.setattr(store, "_get_client", lambda: client)
    monkeypatch.setattr(store, "get_embedder", FakeEmbeddings)
    monkeypatch.setattr(store.settings, "qdrant_collection", "dense-test")
    monkeypatch.setattr(store.settings, "rag_sparse_collection", "sparse-test")
    monkeypatch.setattr(store.settings, "rag_hybrid", True)
    monkeypatch.setattr(store.settings, "rag_candidate_k", 3)

    chunk = Document(
        page_content="Dividend tax treatment",
        metadata={
            "source_path": "chapter.pdf",
            "chunk_index": 0,
            "page_number": 4,
            "module_no": 1,
            "chapter_no": 2,
            "seen": False,
        },
    )
    store.upsert_chunks([chunk])

    chunks, point_ids = store.fetch_all_chunks(module_no=1, chapter_no=2)
    assert store.search_seen_chunks("dividend tax", top_k=1) == []

    store.mark_chunks_seen(point_ids, chunks)

    results = store.search_seen_chunks("dividend tax", top_k=1)
    assert len(results) == 1
    assert results[0].page_content == chunk.page_content
    client.close()
