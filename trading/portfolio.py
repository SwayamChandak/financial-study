"""Serialise orders, positions, and the account snapshot for the API."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.models import (
    STARTING_CAPITAL,
    Account,
    Fill,
    Order,
    Position,
)
from learning.service import Chapter
from trading import quotes
from trading.clock import market_open
from trading.matching import money
from trading.service import (
    LONG,
    OPEN,
    aware,
    get_or_create_account,
    pending_orders,
)
from trading.unlocks import is_unlocked

BENCHMARK_SYMBOL = "^NSEI"
CAGR_MIN_DAYS = 30


def num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def iso(moment: datetime | None) -> str | None:
    return None if moment is None else aware(moment).isoformat()


def order_view(order: Order) -> dict[str, Any]:
    return {
        "id": str(order.id),
        "client_order_id": order.client_order_id,
        "symbol": order.symbol,
        "side": order.side,
        "order_type": order.order_type,
        "product": order.product,
        "quantity": order.quantity,
        "limit_price": num(order.limit_price),
        "trigger_price": num(order.trigger_price),
        "stop_loss_price": num(order.stop_loss_price),
        "target_price": num(order.target_price),
        "status": order.status,
        "triggered": order.triggered_at is not None,
        "reserved": num(order.reserved),
        "placed_at": iso(order.placed_at),
        "filled_price": num(order.filled_price),
        "filled_at": iso(order.filled_at),
        "after_hours": order.after_hours,
        "closes_position": order.closes_position,
        "note": order.note,
    }


def fill_view(fill: Fill) -> dict[str, Any]:
    return {
        "id": str(fill.id),
        "order_id": str(fill.order_id),
        "position_id": str(fill.position_id),
        "symbol": fill.symbol,
        "side": fill.side,
        "product": fill.product,
        "quantity": fill.quantity,
        "price": num(fill.price),
        "realized_pnl": num(fill.realized_pnl),
        "filled_at": iso(fill.filled_at),
        "after_hours": fill.after_hours,
    }


def reward_to_risk(position: Position) -> float | None:
    stop, target = position.stop_loss_price, position.target_price
    if stop is None or target is None:
        return None
    long = position.direction == LONG
    risk = position.avg_entry - stop if long else stop - position.avg_entry
    reward = target - position.avg_entry if long else position.avg_entry - target
    if risk <= 0 or reward <= 0:
        return None
    return round(float(reward / risk), 2)


def unrealized(position: Position, ltp: Decimal) -> Decimal:
    move = ltp - position.avg_entry
    return money((move if position.direction == LONG else -move) * position.quantity)


def position_view(
    position: Position,
    ltp: Decimal | None,
    completed: Sequence[Chapter],
    *,
    now: datetime,
) -> dict[str, Any]:
    exit_avg = (
        position.exit_value / position.exit_qty if position.exit_qty else None
    )
    open_pnl = unrealized(position, ltp) if ltp is not None and position.status == OPEN else None
    cost = position.avg_entry * position.quantity
    end = aware(position.closed_at) if position.closed_at else now
    return {
        "id": str(position.id),
        "symbol": position.symbol,
        "name": position.name,
        "product": position.product,
        "direction": position.direction,
        "status": position.status,
        "quantity": position.quantity,
        "avg_entry": num(position.avg_entry),
        "avg_exit": None if exit_avg is None else round(float(exit_avg), 4),
        "ltp": num(ltp),
        "unrealized_pnl": num(open_pnl),
        "unrealized_pct": (
            round(float(open_pnl / cost * 100), 2) if open_pnl is not None and cost else None
        ),
        "realized_pnl": num(position.realized_pnl),
        "stop_loss_price": num(position.stop_loss_price),
        "target_price": num(position.target_price),
        "reward_to_risk": (
            reward_to_risk(position) if is_unlocked("target_rrr", completed) else None
        ),
        "opened_at": iso(position.opened_at),
        "closed_at": iso(position.closed_at),
        "held_seconds": int((end - aware(position.opened_at)).total_seconds()),
    }


async def _quotes_for(symbols: set[str]) -> dict[str, quotes.Quote]:
    ordered = sorted(symbols)
    results = await asyncio.gather(
        *(quotes.get_quote(symbol) for symbol in ordered), return_exceptions=True
    )
    return {
        symbol: result
        for symbol, result in zip(ordered, results, strict=True)
        if isinstance(result, quotes.Quote)
    }


async def snapshot(
    session: AsyncSession,
    user_id: UUID,
    completed: Sequence[Chapter],
    now: datetime,
) -> dict[str, Any]:
    account = await get_or_create_account(session, user_id)
    await session.refresh(account)
    open_positions = list(
        await session.scalars(
            select(Position).where(Position.user_id == user_id, Position.status == OPEN)
        )
    )
    realized = sum(
        (
            row
            for row in await session.scalars(
                select(Position.realized_pnl).where(Position.user_id == user_id)
            )
        ),
        Decimal(0),
    )
    pending = await pending_orders(session, user_id)
    wanted = {position.symbol for position in open_positions} | {BENCHMARK_SYMBOL}
    prices = await _quotes_for(wanted)

    stale: list[str] = []
    value = Decimal(0)
    open_pnl = Decimal(0)
    invested = Decimal(0)
    for position in open_positions:
        quote = prices.get(position.symbol)
        ltp = quote.price if quote else position.avg_entry
        if quote is None:
            stale.append(position.symbol)
        principal = money(position.avg_entry * position.quantity)
        pnl = unrealized(position, ltp)
        invested += principal
        open_pnl += pnl
        value += (money(ltp * position.quantity) if position.direction == LONG else principal + pnl)

    reserved = sum((order.reserved for order in pending), Decimal(0))
    equity = money(account.cash + value)
    nifty = prices.get(BENCHMARK_SYMBOL)
    if account.benchmark_start is None and nifty is not None:
        account.benchmark_start = nifty.price

    returns = None
    if is_unlocked("delivery_orders", completed):
        days = max((now - aware(account.created_at)).days, 0)
        absolute = float((equity - STARTING_CAPITAL) / STARTING_CAPITAL * 100)
        cagr = None
        if days >= CAGR_MIN_DAYS:
            ratio = float(equity / STARTING_CAPITAL)
            cagr = round((ratio ** (365 / days) - 1) * 100, 2) if ratio > 0 else -100.0
        returns = {"absolute_pct": round(absolute, 2), "cagr_pct": cagr, "days": days}

    benchmark = None
    if is_unlocked("benchmark", completed) and nifty and account.benchmark_start:
        start = account.benchmark_start
        benchmark = {
            "symbol": BENCHMARK_SYMBOL,
            "name": "Nifty 50",
            "start": num(start),
            "current": num(nifty.price),
            "return_pct": round(float((nifty.price - start) / start * 100), 2),
        }

    return {
        "starting_capital": float(STARTING_CAPITAL),
        "cash": num(account.cash),
        "reserved": num(reserved),
        "available_cash": num(account.cash - reserved),
        "invested": num(invested),
        "market_value": num(value),
        "equity": num(equity),
        "unrealized_pnl": num(open_pnl),
        "realized_pnl": num(realized),
        "total_pnl": num(equity - STARTING_CAPITAL),
        "open_positions": len(open_positions),
        "returns": returns,
        "benchmark": benchmark,
        "stale_symbols": stale,
        "prices_delayed": True,
    }


async def positions_view(
    session: AsyncSession,
    user_id: UUID,
    completed: Sequence[Chapter],
    now: datetime,
    status: str,
) -> list[dict[str, Any]]:
    rows = list(
        await session.scalars(
            select(Position)
            .where(Position.user_id == user_id, Position.status == status.upper())
            .order_by(Position.opened_at.desc())
        )
    )
    prices = await _quotes_for({row.symbol for row in rows}) if status == "open" else {}
    return [
        position_view(
            row,
            prices[row.symbol].price if row.symbol in prices else None,
            completed,
            now=now,
        )
        for row in rows
    ]


async def quote_view(symbol: str, now: datetime) -> dict[str, Any]:
    quote = await quotes.get_quote(symbol)
    return {
        "symbol": quote.symbol,
        "name": quote.name,
        "price": float(quote.price),
        "currency": "INR",
        "market_time": iso(quote.market_time),
        "market_open": market_open(now, quote.market_time),
    }


def require_found(value: object, message: str) -> None:
    if value is None:
        raise HTTPException(404, message)
