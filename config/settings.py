"""
Application settings — loaded from environment variables or a .env file.
"""

from __future__ import annotations

import os

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application settings for the studying agent.
    Overridable via environment variables or a .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Web UI
    serve_static: bool = Field(default=True)

    # LLM — Chatbot
    llm_chat_model_name: str = Field(default="ollama:llama3.2")

    # LLM — Study / summary
    llm_study_model_name: str = Field(default="ollama:llama3.2")

    llm_temperature: float = Field(default=0.2)
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama3.2")
    llm_key_encryption_key: SecretStr = Field(default=SecretStr(""))
    llm_session_ttl_seconds: int = Field(default=43200, ge=60, le=604800)

    # Accounts
    auth_session_ttl_seconds: int = Field(default=604800, ge=300, le=2592000)
    auth_login_max_failures: int = Field(default=5, ge=1)
    auth_login_window_seconds: int = Field(default=900, ge=60)

    # Embeddings
    embedding_model_name: str = Field(default="BAAI/bge-small-en-v1.5")
    embedding_normalize: bool = Field(default=True)

    # Qdrant vector store
    qdrant_url: str = Field(default="http://localhost:6333")
    qdrant_collection: str = Field(default="zerodha-varsity-v2")
    rag_sparse_collection: str = Field(default="zerodha-varsity-v2-sparse")
    rag_top_k: int = Field(default=5, ge=1)
    rag_candidate_k: int = Field(default=20, ge=1, le=100)
    rag_grade_chunks: bool = Field(default=True)
    rag_hybrid: bool = Field(default=True)
    rag_rerank: bool = Field(default=False)
    rag_query_condensation_enabled: bool = Field(default=True)

    # Ingestion
    chunk_size: int = Field(default=600)
    chunk_overlap: int = Field(default=75)

    # LangSmith — tracing
    langsmith_tracing: bool = Field(default=True)
    langsmith_api_key: str = Field(default="")
    langsmith_project: str = Field(default="financial-study")

    # PostgreSQL — session ownership and study progress
    database_url: str = Field(
        default="postgresql+asyncpg://localhost:5432/financial_study"
    )

    # Redis — chat memory and quiz cache
    redis_url: str = Field(default="redis://localhost:6379")

    # Quiz
    quiz_default_count: int = Field(default=10)
    quiz_cache_ttl: int = Field(default=3600)


def setup_langsmith() -> None:
    """Configure LangSmith tracing from application settings."""
    os.environ.setdefault("LANGSMITH_TRACING", str(settings.langsmith_tracing).lower())
    if settings.langsmith_api_key:
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ.setdefault("LANGSMITH_PROJECT", settings.langsmith_project)


settings = Settings()
