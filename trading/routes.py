"""Paper-trading endpoints, all behind sign-in."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from auth.deps import CurrentUser, current_user
from frontend.market import valid_symbol
from infrastructure.database.models import Fill, Order
from infrastructure.database.session import Session
from learning.service import completed_chapters
from llm.routes import session_id
from trading import portfolio, service
from trading.review import review_position
from trading.schemas import OrderChange, OrderIn
from trading.unlocks import capabilities, require_feature

router = APIRouter(
    prefix="/api/trade", tags=["Paper trading"], dependencies=[Depends(current_user)]
)
HISTORY_LIMIT = 100


def utcnow() -> datetime:
    return datetime.now(UTC)


@router.get("/capabilities")
async def get_capabilities(user: CurrentUser, session: Session) -> dict[str, object]:
    return capabilities(await completed_chapters(session, user.id))


@router.get("/quote/{symbol}")
async def get_quote(symbol: str) -> dict[str, Any]:
    return await portfolio.quote_view(valid_symbol(symbol), utcnow())


@router.get("/account")
async def get_account(user: CurrentUser, session: Session) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    now = utcnow()
    await service.reconcile(session, user.id, now)
    result = await portfolio.snapshot(session, user.id, completed, now)
    await session.commit()
    return result


@router.post("/orders", status_code=201)
async def post_order(
    body: OrderIn, user: CurrentUser, session: Session
) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    order = await service.place_order(session, user.id, completed, body, utcnow())
    await session.commit()
    return portfolio.order_view(order)


@router.get("/orders")
async def list_orders(user: CurrentUser, session: Session) -> list[dict[str, Any]]:
    completed = await completed_chapters(session, user.id)
    require_feature("advanced_orders", completed)
    await service.reconcile(session, user.id, utcnow())
    rows = await session.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc(), Order.created_at.desc())
        .limit(HISTORY_LIMIT)
    )
    result = [portfolio.order_view(order) for order in rows]
    await session.commit()
    return result


@router.patch("/orders/{order_id}")
async def patch_order(
    order_id: UUID, body: OrderChange, user: CurrentUser, session: Session
) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    order = await service.modify_order(
        session, user.id, order_id, body, completed, utcnow()
    )
    await session.commit()
    return portfolio.order_view(order)


@router.delete("/orders/{order_id}")
async def delete_order(
    order_id: UUID, user: CurrentUser, session: Session
) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    order = await service.cancel_order(session, user.id, order_id, completed, utcnow())
    await session.commit()
    return portfolio.order_view(order)


@router.get("/positions")
async def list_positions(
    user: CurrentUser,
    session: Session,
    status: Annotated[Literal["open", "closed"], Query()] = "open",
) -> list[dict[str, Any]]:
    completed = await completed_chapters(session, user.id)
    now = utcnow()
    await service.reconcile(session, user.id, now)
    result = await portfolio.positions_view(session, user.id, completed, now, status)
    await session.commit()
    return result


@router.get("/fills")
async def list_fills(user: CurrentUser, session: Session) -> list[dict[str, Any]]:
    completed = await completed_chapters(session, user.id)
    require_feature("advanced_orders", completed)
    await service.reconcile(session, user.id, utcnow())
    rows = await session.scalars(
        select(Fill)
        .where(Fill.user_id == user.id)
        .order_by(Fill.filled_at.desc())
        .limit(HISTORY_LIMIT)
    )
    result = [portfolio.fill_view(fill) for fill in rows]
    await session.commit()
    return result


class ReviewRequest(BaseModel):
    regenerate: bool = False


@router.post("/positions/{position_id}/review")
async def post_review(
    position_id: UUID,
    request: Request,
    user: CurrentUser,
    session: Session,
    body: ReviewRequest | None = None,
) -> dict[str, Any]:
    completed = await completed_chapters(session, user.id)
    result = await review_position(
        session,
        user.id,
        position_id,
        completed,
        session_id(request),
        regenerate=bool(body and body.regenerate),
    )
    await session.commit()
    return result
