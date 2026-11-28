"""Structured LLM response models and conservative parsing helpers."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import BaseModel


class BinaryDecision(BaseModel):
    """A yes/no or pass/fail decision returned by a model."""

    decision: bool


class CondensedQuery(BaseModel):
    """A standalone query with conversational references resolved."""

    query: str


class RelevantChunks(BaseModel):
    """Indices of chunks judged relevant to a question."""

    relevant_indices: list[int]


def _first_token(text: str) -> str:
    if not text.strip():
        return ""
    return text.strip().split(maxsplit=1)[0].strip("`.,:;!?()[]{}").upper()


def invoke_structured[T: BaseModel](
    llm: BaseChatModel,
    messages: Sequence[BaseMessage],
    schema: type[T],
    fallback: Callable[[str], T],
) -> T:
    """Prefer provider-native structured output, with a strict first-token fallback."""
    try:
        structured_llm = llm.with_structured_output(schema)
        result = structured_llm.invoke(list(messages))
        if isinstance(result, schema):
            return result
        if isinstance(result, dict):
            return schema.model_validate(result)
    except Exception:
        pass

    raw = llm.invoke(list(messages))
    text = getattr(raw, "text", str(raw))
    try:
        return schema.model_validate(json.loads(text))
    except Exception:
        return fallback(_first_token(text))


def binary_fallback(token: str) -> BinaryDecision:
    return BinaryDecision(decision=token in {"YES", "PASS", "TRUE"})


def relevant_chunks_fallback(_token: str) -> RelevantChunks:
    """Treat unstructured chunk-grading output as no evidence."""
    return RelevantChunks(relevant_indices=[])
