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

from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings

from config.settings import settings

BGE_QUERY_PROMPT = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=2)
def _load(model_name: str, normalize_embeddings: bool) -> HuggingFaceEmbeddings:
    normalize = {"normalize_embeddings": normalize_embeddings}
    return HuggingFaceEmbeddings(
        model_name=model_name,
        encode_kwargs=normalize,
        query_encode_kwargs={**normalize, "prompt": BGE_QUERY_PROMPT},
    )


def get_embedder() -> HuggingFaceEmbeddings:
    """
    Return a HuggingFaceEmbeddings object configured with the model and
    normalization options from application settings.

    The model is loaded once per process; loading it on every query made each
    chat and review request pay the full start-up cost.
    """
    return _load(settings.embedding_model_name, settings.embedding_normalize)
