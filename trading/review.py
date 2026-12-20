"""AI review of a closed trade, grounded in the ingested course content."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context  # pyright: ignore[reportUnknownVariableType]
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import settings
from graph.structured import invoke_structured
from infrastructure.database.models import Fill, Order, Position, TradeReview
from ingestion.store import search_chunks
from learning.service import Chapter
from llm.credentials import resolve_selection
from llm.factory import get_chat_model
from trading import quotes
from trading.analysis import Tag, entry_context, tags_for
from trading.portfolio import iso, reward_to_risk
from trading.service import CLOSED, LONG, aware

logger = logging.getLogger(__name__)

COURSE_MODULES = (1, 2)
PASSAGES_PER_TAG = 2
MAX_EVIDENCE = 8
PASSAGE_CHARS = 700
MAX_ISSUES = 5


class ReviewError(Exception):
    """The reviewer could not produce a usable answer."""


class IssueDraft(BaseModel):
    observation: str
    module: int
    chapter: int


class ReviewDraft(BaseModel):
    summary: str
    went_well: list[str] = Field(default_factory=list)
    issues: list[IssueDraft] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class Evidence:
    module: int
    chapter: int
    title: str
    section: str
    text: str
    chunk_index: int


def _unreadable(_token: str) -> ReviewDraft:
    raise ReviewError("The reviewer returned an answer that could not be read.")


async def collect_facts(
    session: AsyncSession, position: Position
) -> dict[str, Any]:
    fills = list(
        await session.scalars(
            select(Fill)
            .where(Fill.position_id == position.id)
            .order_by(Fill.filled_at)
        )
    )
    order_ids = {fill.order_id for fill in fills}
    orders = {
        order.id: order
        for order in await session.scalars(select(Order).where(Order.id.in_(order_ids)))
    }
    opening_side = "BUY" if position.direction == LONG else "SELL"
    entries = [orders[f.order_id] for f in fills if f.side == opening_side]
    exits = [orders[f.order_id] for f in fills if f.side != opening_side]
    closed_at = aware(position.closed_at or position.opened_at)
    stops = list(
        await session.scalars(
            select(Order).where(
                Order.user_id == position.user_id,
                Order.symbol == position.symbol,
                Order.product == position.product,
                Order.closes_position.is_(True),
                Order.order_type.in_(("SL", "SL_M")),
                Order.placed_at >= position.opened_at,
                Order.placed_at <= closed_at,
            )
        )
    )
    exit_value = position.exit_value
    exit_price = float(exit_value / position.exit_qty) if position.exit_qty else None
    cost = position.avg_entry * position.entry_qty
    held = int((closed_at - aware(position.opened_at)).total_seconds())
    facts: dict[str, Any] = {
        "symbol": position.symbol,
        "product": position.product,
        "direction": position.direction,
        "quantity": position.entry_qty,
        "entry_price": float(position.avg_entry),
        "exit_price": None if exit_price is None else round(exit_price, 2),
        "opened_at": iso(position.opened_at),
        "closed_at": iso(position.closed_at),
        "held_seconds": held,
        "pnl": float(position.realized_pnl),
        "pnl_pct": round(float(position.realized_pnl / cost * 100), 2) if cost else 0.0,
        "stop_loss_set": position.stop_loss_price is not None or bool(stops),
        "target_set": position.target_price is not None,
        "reward_to_risk": reward_to_risk(position),
        "exited_by_stop": any(order.order_type in {"SL", "SL_M"} for order in exits),
        "entered_after_hours": any(order.after_hours for order in entries),
    }
    try:
        daily = await quotes.get_daily_candles(position.symbol)
    except HTTPException:
        logger.warning("Reviewing %s without chart context", position.symbol)
        daily = []
    facts.update(entry_context(daily, aware(position.opened_at)))
    return facts


def _passages(tags: Sequence[Tag]) -> dict[str, list[Evidence]]:
    found: dict[str, list[Evidence]] = {}
    for tag in tags:
        documents = search_chunks(
            tag.query, PASSAGES_PER_TAG, modules=COURSE_MODULES
        )
        found[tag.key] = [
            Evidence(
                module=int(doc.metadata["module_no"]),
                chapter=int(doc.metadata["chapter_no"]),
                title=str(doc.metadata.get("chapter_title") or ""),
                section=str(doc.metadata.get("section_title") or ""),
                text=doc.page_content[:PASSAGE_CHARS],
                chunk_index=int(doc.metadata.get("chunk_index", 0)),
            )
            for doc in documents
            if "module_no" in doc.metadata and "chapter_no" in doc.metadata
        ]
    return found


def _unique_evidence(by_tag: dict[str, list[Evidence]]) -> list[Evidence]:
    seen: set[tuple[int, int, int]] = set()
    unique: list[Evidence] = []
    for items in by_tag.values():
        for item in items:
            key = (item.module, item.chapter, item.chunk_index)
            if key not in seen and len(unique) < MAX_EVIDENCE:
                seen.add(key)
                unique.append(item)
    return sorted(unique, key=lambda e: (e.module, e.chapter, e.chunk_index))


SYSTEM_PROMPT = (
    "You are a patient trading coach for a beginner learning Indian stock markets "
    "from the Zerodha Varsity course. Review ONE closed paper trade.\n"
    "Rules:\n"
    "- Use only the trade facts and course passages provided. Never mention company "
    "news, earnings, results dates, or events: none are provided.\n"
    "- Every issue must be grounded in a provided fact and cite a (module, chapter) "
    "that appears in the course passages.\n"
    "- Be specific, kind and brief. Plain language, no jargon without explanation.\n"
    "- Praise what was done well (e.g. a stop-loss, trading with the trend) only if "
    "the facts show it.\n"
    "- Paper trading uses virtual money; do not give investment advice.\n"
    "Return JSON with: summary (2-3 sentences), went_well (0-3 strings), issues "
    "(0-5 items of {observation, module, chapter}), next_steps (1-3 concrete "
    "actions)."
)


def _prompt(
    facts: dict[str, Any], tags: Sequence[Tag], evidence: Sequence[Evidence]
) -> list[SystemMessage | HumanMessage]:
    passages = "\n\n".join(
        f'[Module {e.module}, Chapter {e.chapter} "{e.title}"'
        f'{" - " + e.section if e.section else ""}]\n{e.text}'
        for e in evidence
    )
    noted = "\n".join(f"- {tag.fact}" for tag in tags)
    return [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Trade facts (JSON):\n{json.dumps(facts, indent=2)}\n\n"
                f"Things worth noting:\n{noted}\n\n"
                f"Course passages:\n{passages or '(none found)'}"
            )
        ),
    ]


def _draft(
    llm_session_id: str | None,
    facts: dict[str, Any],
    tags: Sequence[Tag],
    evidence: Sequence[Evidence],
) -> ReviewDraft:
    with tracing_context(enabled=False if llm_session_id else None):
        llm = get_chat_model(
            resolve_selection(llm_session_id),
            role="chat",
            temperature=0.2,
            max_tokens=1500,
        )
        return invoke_structured(
            llm, _prompt(facts, tags, evidence), ReviewDraft, _unreadable
        )


def compose(
    draft: ReviewDraft,
    tags: Sequence[Tag],
    by_tag: dict[str, list[Evidence]],
) -> dict[str, Any]:
    """Keep only citations backed by retrieved passages, and fill gaps from the tags."""
    titles: dict[Chapter, str] = {}
    for items in by_tag.values():
        for item in items:
            titles.setdefault((item.module, item.chapter), item.title)

    issues: list[dict[str, Any]] = []
    cited: set[Chapter] = set()
    for issue in draft.issues:
        key = (issue.module, issue.chapter)
        if key in titles and issue.observation.strip() and len(issues) < MAX_ISSUES:
            cited.add(key)
            issues.append(
                {
                    "observation": issue.observation.strip(),
                    "module": key[0],
                    "chapter": key[1],
                    "chapter_title": titles[key],
                }
            )
    for tag in tags:
        if tag.key == "good_process" or len(issues) >= MAX_ISSUES:
            continue
        first = next(iter(by_tag.get(tag.key, [])), None)
        if first is None or (first.module, first.chapter) in cited:
            continue
        cited.add((first.module, first.chapter))
        issues.append(
            {
                "observation": tag.fact,
                "module": first.module,
                "chapter": first.chapter,
                "chapter_title": first.title,
            }
        )
    return {
        "summary": draft.summary.strip(),
        "went_well": [text.strip() for text in draft.went_well if text.strip()][:3],
        "issues": issues,
        "next_steps": [text.strip() for text in draft.next_steps if text.strip()][:3],
    }


def present(
    review: TradeReview, completed: Sequence[Chapter], *, cached: bool
) -> dict[str, Any]:
    done = set(completed)
    content = dict(review.content)
    content["issues"] = [
        {**issue, "studied": (issue["module"], issue["chapter"]) in done}
        for issue in content["issues"]
    ]
    return {
        "position_id": str(review.position_id),
        "created_at": iso(review.created_at),
        "model": review.model,
        "cached": cached,
        **content,
    }


async def review_position(
    session: AsyncSession,
    user_id: UUID,
    position_id: UUID,
    completed: Sequence[Chapter],
    llm_session_id: str | None,
    *,
    regenerate: bool = False,
) -> dict[str, Any]:
    position = await session.get(Position, position_id)
    if position is None or position.user_id != user_id:
        raise HTTPException(404, "Position not found.")
    if position.status != CLOSED:
        raise HTTPException(409, "Close this position before asking for a review.")
    stored = await session.get(TradeReview, position_id)
    if stored is not None and not regenerate:
        return present(stored, completed, cached=True)

    facts = await collect_facts(session, position)
    # Release the connection while retrieval and the LLM run.
    await session.rollback()
    tags = tags_for(facts)
    try:
        by_tag = await asyncio.to_thread(_passages, tags)
        draft = await asyncio.to_thread(
            _draft, llm_session_id, facts, tags, _unique_evidence(by_tag)
        )
    except ReviewError as exc:
        raise HTTPException(502, str(exc)) from None
    except HTTPException:
        raise
    except Exception:
        logger.warning("Trade review failed; provider details suppressed.")
        raise HTTPException(
            502,
            "The AI reviewer could not be reached. Check your LLM settings and "
            "that the study material is ingested.",
        ) from None

    content = {**compose(draft, tags, by_tag), "facts": facts}
    model = (
        selection.model
        if (selection := resolve_selection(llm_session_id))
        else settings.llm_chat_model_name
    )
    stored = await session.get(TradeReview, position_id)
    if stored is None:
        stored = TradeReview(
            position_id=position_id,
            user_id=user_id,
            content=content,
            model=model,
            created_at=datetime.now(UTC),
        )
        session.add(stored)
    else:
        stored.content = content
        stored.model = model
        stored.created_at = datetime.now(UTC)
    await session.flush()
    return present(stored, completed, cached=False)
