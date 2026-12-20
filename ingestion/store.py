"""
Vector store — persists embedded chunks into Qdrant and exposes a retriever.

Collection : zerodha-varsity  (configurable via settings.qdrant_collection)
Backend    : Qdrant running locally at http://localhost:6333
Distance   : Cosine (matches L2-normalized bge-small-en-v1.5 embeddings)
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from hashlib import blake2b
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Condition,
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    Modifier,
    PointStruct,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)
from sentence_transformers import CrossEncoder

from config.settings import settings
from ingestion.embedder import get_embedder

# Output dimension of BAAI/bge-small-en-v1.5.
_EMBEDDING_DIM = 384
_SPARSE_VECTOR_NAME = "text"
_BM25_K1 = 1.2
_RRF_K = 60


def _get_client() -> QdrantClient:
    return QdrantClient(url=settings.qdrant_url)


def _assert_embedding_model(client: QdrantClient) -> None:
    recorded = (
        client.get_collection(settings.qdrant_collection).config.metadata or {}
    ).get("embedding_model")
    if recorded != settings.embedding_model_name:
        raise RuntimeError(
            f"Collection {settings.qdrant_collection!r} was embedded with {recorded!r}, "
            f"but EMBEDDING_MODEL_NAME is {settings.embedding_model_name!r}. "
            "Run `python -m ingestion.reembed` to migrate the vectors."
        )


def get_vector_store() -> QdrantVectorStore:
    """
    Connect to the Qdrant instance and return a QdrantVectorStore.
    Creates the collection with cosine distance if it does not exist yet, and
    refuses to use a collection whose vectors came from a different model.
    """
    client = _get_client()

    if not client.collection_exists(settings.qdrant_collection):
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(size=_EMBEDDING_DIM, distance=Distance.COSINE),
            metadata={"embedding_model": settings.embedding_model_name},
        )
    else:
        _assert_embedding_model(client)

    return QdrantVectorStore(
        client=client,
        collection_name=settings.qdrant_collection,
        embedding=get_embedder(),
    )


def _ensure_sparse_collection(client: QdrantClient) -> None:
    if not client.collection_exists(settings.rag_sparse_collection):
        client.create_collection(
            collection_name=settings.rag_sparse_collection,
            vectors_config={},
            sparse_vectors_config={
                _SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)
            },
        )


def _sparse_vector(text: str, *, is_query: bool = False) -> SparseVector | None:
    frequencies = Counter(_TOKEN_RE.findall(text.lower()))
    if not frequencies:
        return None

    indices: list[int] = []
    values: list[float] = []
    for token, frequency in sorted(frequencies.items()):
        digest = blake2b(token.encode("utf-8"), digest_size=4).digest()
        indices.append(int.from_bytes(digest, byteorder="big"))
        values.append(
            1.0
            if is_query
            else frequency * (_BM25_K1 + 1.0) / (frequency + _BM25_K1)
        )
    return SparseVector(indices=indices, values=values)


def _chunk_id(chunk: Document) -> str:
    identity_parts = [
        str(chunk.metadata.get(key, ""))
        for key in ("source_path", "chunk_index", "page_number")
    ]
    identity = "|".join(identity_parts)
    if not any(identity_parts):
        identity = chunk.page_content
    return str(uuid5(NAMESPACE_URL, identity))


def upsert_chunks(chunks: list[Document]) -> None:
    """
    Embed *chunks* with the configured embedding model and upsert them into Qdrant.

    All source metadata (module_number, chapter_number, source_path) is
    stored alongside each vector and is available for filtered retrieval.
    """
    if not chunks:
        return

    point_ids = [_chunk_id(chunk) for chunk in chunks]
    get_vector_store().add_documents(chunks, ids=point_ids)

    client = _get_client()
    _ensure_sparse_collection(client)
    sparse_points = [
        PointStruct(
            id=point_id,
            vector={_SPARSE_VECTOR_NAME: sparse_vector},
            payload={"page_content": chunk.page_content, "metadata": chunk.metadata},
        )
        for point_id, chunk in zip(point_ids, chunks, strict=True)
        if (sparse_vector := _sparse_vector(chunk.page_content)) is not None
    ]
    if sparse_points:
        client.upsert(
            collection_name=settings.rag_sparse_collection,
            points=sparse_points,
        )


def fetch_all_chunks(
    module_no: int,
    chapter_no: int,
) -> tuple[list[Document], list[Any]]:
    """
    Return *all* stored chunks for the given module and chapter.

    Unlike get_retriever (which uses semantic similarity and a top-k limit),
    this function scrolls through the entire Qdrant collection and returns
    every point whose metadata matches the given module_no and chapter_no.

    Args:
      module_no:   Module number to filter on (``metadata.module_no``).
      chapter_no:  Chapter number to filter on (``metadata.chapter_no``).

    Returns:
      A tuple of (documents, point_ids) where:
        documents  — list of Document objects reconstructed from Qdrant payloads
        point_ids  — Qdrant point IDs in the same order as documents
    """
    client = _get_client()
    scroll_filter = Filter(
        must=[
            FieldCondition(key="metadata.module_no", match=MatchValue(value=module_no)),
            FieldCondition(
                key="metadata.chapter_no", match=MatchValue(value=chapter_no)
            ),
        ]
    )

    documents: list[Document] = []
    point_ids: list[Any] = []
    offset = None

    while True:
        records, next_offset = client.scroll(
            collection_name=settings.qdrant_collection,
            scroll_filter=scroll_filter,
            with_payload=True,
            with_vectors=False,
            limit=100,
            offset=offset,
        )
        for record in records:
            payload = record.payload or {}
            doc = Document(
                page_content=payload.get("page_content", ""),
                metadata=payload.get("metadata", {}),
            )
            documents.append(doc)
            point_ids.append(record.id)

        if next_offset is None:
            break
        offset = next_offset

    return documents, point_ids


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _document_key(document: Document) -> str:
    metadata = document.metadata
    if "source_path" in metadata and "chunk_index" in metadata:
        return f"{metadata['source_path']}|{metadata['chunk_index']}"
    return document.page_content


def search_seen_chunks(query: str, top_k: int = 5) -> list[Document]:
    """Return seen chunks ranked by dense retrieval and optional BM25 RRF."""
    seen_filter = Filter(
        must=[FieldCondition(key="metadata.seen", match=MatchValue(value=True))]
    )
    return _search(query, top_k, seen_filter)


def chapters_filter(chapters: Sequence[tuple[int, int]]) -> Filter:
    """Match chunks belonging to any of the given (module, chapter) pairs."""
    return Filter(
        should=[
            Filter(
                must=[
                    FieldCondition(
                        key="metadata.module_no", match=MatchValue(value=module_no)
                    ),
                    FieldCondition(
                        key="metadata.chapter_no", match=MatchValue(value=chapter_no)
                    ),
                ]
            )
            for module_no, chapter_no in chapters
        ]
    )


def search_chunks(
    query: str,
    top_k: int = 5,
    *,
    chapters: Sequence[tuple[int, int]] | None = None,
    modules: Sequence[int] | None = None,
) -> list[Document]:
    """Search chunks restricted to given (module, chapter) pairs and/or modules.

    ``chapters=[]`` means "nothing is allowed" and returns no results; ``None``
    leaves that dimension unrestricted.
    """
    if chapters is not None and not chapters:
        return []
    conditions: list[Condition] = []
    if modules is not None:
        conditions.append(
            FieldCondition(
                key="metadata.module_no", match=MatchAny(any=list(modules))
            )
        )
    if chapters is not None:
        conditions.append(chapters_filter(chapters))
    return _search(query, top_k, Filter(must=conditions) if conditions else None)


def _search(
    query: str, top_k: int, query_filter: Filter | None
) -> list[Document]:
    if top_k <= 0:
        return []

    store = get_vector_store()
    candidate_count = max(top_k, settings.rag_candidate_k)
    dense_results = store.similarity_search_with_score(
        query=query,
        k=candidate_count,
        filter=query_filter,
    )
    dense_documents = [document for document, _ in dense_results]
    if not settings.rag_hybrid:
        return dense_documents[:top_k]

    sparse_query = _sparse_vector(query, is_query=True)
    if sparse_query is None:
        return dense_documents[:top_k]

    client = _get_client()
    _ensure_sparse_collection(client)
    sparse_response = client.query_points(
        collection_name=settings.rag_sparse_collection,
        query=sparse_query,
        using=_SPARSE_VECTOR_NAME,
        query_filter=query_filter,
        limit=candidate_count,
        with_payload=True,
    )
    sparse_documents = [
        Document(
            page_content=(point.payload or {}).get("page_content", ""),
            metadata=(point.payload or {}).get("metadata", {}),
        )
        for point in sparse_response.points
    ]

    scores: dict[str, float] = {}
    documents_by_key: dict[str, Document] = {}
    for ranked_documents in (dense_documents, sparse_documents):
        for rank, document in enumerate(ranked_documents, start=1):
            key = _document_key(document)
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank)
            documents_by_key[key] = document

    ranked = sorted(scores, key=lambda key: scores[key], reverse=True)
    results = [documents_by_key[key] for key in ranked[:top_k]]
    return _rerank_candidates(query, results) if settings.rag_rerank else results


@lru_cache(maxsize=1)
def _get_cross_encoder() -> CrossEncoder:
    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")


def _rerank_candidates(query: str, documents: list[Document]) -> list[Document]:
    """Rerank fused candidates with a cross-encoder when explicitly enabled."""
    if not documents:
        return documents
    model = _get_cross_encoder()
    scores = model.predict(  # pyright: ignore[reportUnknownMemberType]
        [(query, document.page_content) for document in documents]
    )
    return [
        document
        for _, document in sorted(
            zip(scores, documents, strict=True), key=lambda item: item[0], reverse=True
        )
    ]


def mark_chunks_seen(
    point_ids: list[Any],
    chunks: list[Document],
) -> None:
    """
    Set ``seen = True`` in the Qdrant payload for each supplied point.

    The full metadata dict is reconstructed for each point (to avoid
    overwriting other metadata fields) with ``seen`` set to ``True``,
    and then written back via ``set_payload``.

    Args:
      point_ids: Qdrant point IDs returned by ``fetch_all_chunks``.
      chunks:    Documents in the same order as *point_ids*.
    """
    client = _get_client()
    for point_id, chunk in zip(point_ids, chunks, strict=False):
        updated_metadata = {**chunk.metadata, "seen": True}
        client.set_payload(
            collection_name=settings.qdrant_collection,
            payload={"metadata": updated_metadata},
            points=[point_id],
        )
    if client.collection_exists(settings.rag_sparse_collection):
        for point_id, chunk in zip(point_ids, chunks, strict=False):
            updated_metadata = {**chunk.metadata, "seen": True}
            client.set_payload(
                collection_name=settings.rag_sparse_collection,
                payload={"metadata": updated_metadata},
                points=[point_id],
            )
