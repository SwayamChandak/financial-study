"""
One-off migration: re-embed every chunk in the dense collection with the
configured embedding model.

Only vectors are replaced. Payloads, point IDs and seen flags are kept. The
collection's recorded embedding model is updated last, after every vector has
been written, so get_vector_store() keeps refusing the collection until the
migration has finished.

Usage:
    python -m ingestion.reembed
"""

from __future__ import annotations

from qdrant_client.models import PointVectors

from config.settings import settings
from ingestion.embedder import get_embedder
from ingestion.store import _get_client

_SCROLL_LIMIT = 256
_BATCH_SIZE = 64


def reembed_collection() -> int:
    client = _get_client()
    name = settings.qdrant_collection
    if not client.collection_exists(name):
        raise RuntimeError(f"Collection {name!r} does not exist; nothing to migrate.")

    points: list[tuple[object, str]] = []
    offset = None
    while True:
        records, offset = client.scroll(
            collection_name=name,
            limit=_SCROLL_LIMIT,
            offset=offset,
            with_payload=["page_content"],
            with_vectors=False,
        )
        points.extend((record.id, (record.payload or {}).get("page_content", "")) for record in records)
        if offset is None:
            break

    expected = client.count(collection_name=name, exact=True).count
    if len(points) != expected:
        raise RuntimeError(f"Scrolled {len(points)} points but the collection holds {expected}.")

    embedder = get_embedder()
    for start in range(0, len(points), _BATCH_SIZE):
        batch = points[start : start + _BATCH_SIZE]
        vectors = embedder.embed_documents([text for _, text in batch])
        client.update_vectors(
            collection_name=name,
            points=[PointVectors(id=point_id, vector=vector) for (point_id, _), vector in zip(batch, vectors, strict=True)],
        )

    if client.count(collection_name=name, exact=True).count != expected:
        raise RuntimeError("Point count changed during migration; metadata not updated.")
    client.update_collection(
        collection_name=name,
        metadata={"embedding_model": settings.embedding_model_name},
    )
    return len(points)


if __name__ == "__main__":
    migrated = reembed_collection()
    print(f"Re-embedded {migrated} points with {settings.embedding_model_name}.")
