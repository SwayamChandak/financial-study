"""Request bodies for the mastery endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReviewSubmit(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    answers: dict[str, str] = Field(max_length=20)
