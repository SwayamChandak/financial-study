"""
Embedder — returns a ready-to-use HuggingFace Embeddings instance.

Model : BAAI/bge-small-en-v1.5 (settings.embedding_model_name)
Dim   : 384
Norm  : L2-normalized (enables cosine similarity via dot product)
Query : retrieval queries are prefixed with BGE's search prompt; documents are not.

The model is downloaded from HuggingFace Hub on first call and cached
locally by the sentence-transformers library.
"""

from __future__ import annotations

from langchain_huggingface import HuggingFaceEmbeddings

from config.settings import settings

BGE_QUERY_PROMPT = "Represent this sentence for searching relevant passages: "


def get_embedder() -> HuggingFaceEmbeddings:
    """
    Instantiate and return a HuggingFaceEmbeddings object configured with
    the model and normalization options from application settings.
    """
    normalize = {"normalize_embeddings": settings.embedding_normalize}
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model_name,
        encode_kwargs=normalize,
        query_encode_kwargs={**normalize, "prompt": BGE_QUERY_PROMPT},
    )
