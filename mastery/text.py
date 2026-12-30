"""Text helpers shared by quiz generation and mastery storage."""

from __future__ import annotations

from hashlib import sha256


def normalise_question(text: str) -> str:
    """Lowercase and strip punctuation/whitespace for duplicate detection."""
    kept = "".join(ch for ch in text.lower() if ch.isalnum() or ch.isspace())
    return " ".join(kept.split())


def question_hash(text: str) -> str:
    """Stable identity for a question, independent of case and punctuation."""
    return sha256(normalise_question(text).encode()).hexdigest()
