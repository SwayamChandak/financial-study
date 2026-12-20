"""Place, fill, cancel, and reconcile paper-trading orders."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontend.market import valid_symbol
from infrastructure.database.models import (
    STARTING_CAPITAL,
    Account,
    Fill,
    Order,
    Position,
)
from learning.service import Chapter
from trading import quotes
from trading.clock import (
    SQUARE_OFF,
    at_ist,
    before_square_off,
    ist_date,
    market_open,
)
from trading.matching import (
    Candle,
    Execution,
    Triggered,
    limit_execution,
    money,
    price_of,
    stop_execution,
)
from trading.schemas import OrderChange, OrderIn
from trading.unlocks import require_feature

logger = logging.getLogger(__name__)

PENDING = "PENDING"
FILLED = "FILLED"
CANCELLED = "CANCELLED"
OPEN = "OPEN"
CLOSED = "CLOSED"
LONG = "LONG"
SHORT = "SHORT"


def reject(message: str, status: int = 400) -> HTTPException:
    return HTTPException(status, message)


def aware(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def get_or_create_account(session: AsyncSession, user_id: UUID) -> Account:
    """Return the learner's account with its row locked for this transaction."""
    account = await session.get(Account, user_id, with_for_update=True)
    if account is None:
        account = Account(user_id=user_id, cash=STARTING_CAPITAL)
        session.add(account)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            account = await session.get(Account, user_id, with_for_update=True)
            if account is None:
                raise
    return account


async def pending_orders(session: AsyncSession, user_id: UUID) -> list[Order]:
    rows = await session.scalars(
        select(Order)
        .where(Order.user_id == user_id, Order.status == PENDING)
        .order_by(Order.placed_at, Order.created_at)
    )
    return list(rows)


async def open_position(
    session: AsyncSession, user_id: UUID, symbol: str, product: str
) -> Position | None:
    return await session.scalar(
        select(Position).where(
            Position.user_id == user_id,
            Position.symbol == symbol,
            Position.product == product,
            Position.status == OPEN,
        )
    )


def available_cash(account: Account, pending: Sequence[Order]) -> Decimal:
    return account.cash - sum((order.reserved for order in pending), Decimal(0))


def require_access(body: OrderIn, completed: Sequence[Chapter]) -> None:
    """Check every chapter-gated feature the order uses."""
    if body.product == "MIS":
        require_feature("intraday_short", completed)
    if body.order_type != "MARKET" or body.stop_loss_price is not None:
        require_feature("advanced_orders", completed)
    if body.target_price is not None:
        require_feature("target_rrr", completed)
    require_feature("delivery_orders", completed)


def check_prices(
    order_type: str,
    side: str,
    limit: Decimal | None,
    trigger: Decimal | None,
    ltp: Decimal,
) -> None:
    if order_type == "MARKET":
        return
    if order_type == "LIMIT":
        if limit is None:
            raise reject("A limit order needs a limit price.")
        return
    if trigger is None:
        raise reject("A stop-loss order needs a trigger price.")
    if order_type == "SL" and limit is None:
        raise reject("An SL order needs both a trigger price and a limit price.")
    if side == "BUY":
        if trigger <= ltp:
            raise reject(
                f"A buy stop-loss trigger must be above the current price of {ltp}."
            )
        if limit is not None and limit < trigger:
            raise reject("For a buy SL order the limit must be at or above the trigger.")
    else:
        if trigger >= ltp:
            raise reject(
                f"A sell stop-loss trigger must be below the current price of {ltp}."
            )
        if limit is not None and limit > trigger:
            raise reject("For a sell SL order the limit must be at or below the trigger.")


def check_plan(
    side: str,
    entry: Decimal,
    stop: Decimal | None,
    target: Decimal | None,
    closes: bool,
) -> None:
    if closes and (stop is not None or target is not None):
        raise reject("Stop-loss and target prices apply only when you open a position.")
    long = side == "BUY"
    if stop is not None and (stop >= entry if long else stop <= entry):
        raise reject(
            f"A stop-loss for a {'buy' if long else 'sell'} must be "
            f"{'below' if long else 'above'} the entry price of {entry}."
        )
    if target is not None and (target <= entry if long else target >= entry):
        raise reject(
            f"A target for a {'buy' if long else 'sell'} must be "
            f"{'above' if long else 'below'} the entry price of {entry}."
        )


def estimated_price(
    order_type: str, trigger: Decimal | None, limit: Decimal | None, ltp: Decimal
) -> Decimal:
    if order_type == "MARKET":
        return ltp
    if order_type == "SL_M":
        return trigger or ltp
    return limit or ltp


def _free_quantity(
    position: Position, pending: Sequence[Order], side: str, exclude: UUID | None = None
) -> int:
    queued = sum(
        order.quantity
        for order in pending
        if order.closes_position
        and order.side == side
        and order.symbol == position.symbol
        and order.product == position.product
        and order.id != exclude
    )
    return position.quantity - queued


async def _resolve_intent(
    session: AsyncSession,
    user_id: UUID,
    body: OrderIn,
    symbol: str,
    pending: Sequence[Order],
) -> bool:
    """Return True when the order closes an existing position."""
    position = await open_position(session, user_id, symbol, body.product)
    if body.side == "SELL":
        if position is not None and position.direction == LONG:
            free = _free_quantity(position, pending, "SELL")
            if body.quantity > free:
                raise reject(
                    f"You can sell at most {free} share(s) of {symbol} "
                    "(shares in pending sell orders are already committed)."
                )
            return True
        if body.product == "CNC":
            raise reject(
                f"You do not hold {symbol} in delivery. Selling shares you do not "
                "own (short selling) is only possible for intraday (MIS) trades."
            )
        return False
    if position is not None and position.direction == SHORT:
        free = _free_quantity(position, pending, "BUY")
        if body.quantity > free:
            raise reject(
                f"You can buy back at most {free} share(s) of {symbol} to cover "
                "your short position."
            )
        return True
    return False


async def place_order(
    session: AsyncSession,
    user_id: UUID,
    completed: Sequence[Chapter],
    body: OrderIn,
    now: datetime,
) -> Order:
    existing = await session.scalar(
        select(Order).where(
            Order.user_id == user_id, Order.client_order_id == body.client_order_id
        )
    )
    if existing is not None:
        return existing

    require_access(body, completed)
    symbol = valid_symbol(body.symbol)
    account = await get_or_create_account(session, user_id)
    await reconcile(session, user_id, now, account)

    quote = await quotes.get_quote(symbol)
    is_open = market_open(now, quote.market_time)
    ltp = quote.price
    limit = body.limit_price if body.order_type in {"LIMIT", "SL"} else None
    trigger = body.trigger_price if body.order_type in {"SL", "SL_M"} else None
    check_prices(body.order_type, body.side, limit, trigger, ltp)
    if body.product == "MIS" and not (is_open and before_square_off(now)):
        raise reject(
            "Intraday (MIS) orders are accepted only while the market is open, "
            "before the 15:20 IST auto square-off."
        )

    pending = await pending_orders(session, user_id)
    closes = await _resolve_intent(session, user_id, body, symbol, pending)
    entry = estimated_price(body.order_type, trigger, limit, ltp)
    check_plan(body.side, entry, body.stop_loss_price, body.target_price, closes)

    reserve = Decimal(0) if closes else money(entry * body.quantity)
    available = available_cash(account, pending)
    if reserve > available:
        raise reject(
            f"Not enough cash: this order needs {reserve} but only {available} "
            "is available."
        )

    marketable = is_open and (
        (body.order_type == "LIMIT" and limit is not None)
        and ((body.side == "BUY" and limit >= ltp) or (body.side == "SELL" and limit <= ltp))
    )
    fills_now = body.order_type == "MARKET" or marketable
    order = Order(
        id=uuid4(),
        user_id=user_id,
        client_order_id=body.client_order_id,
        symbol=symbol,
        side=body.side,
        order_type=body.order_type,
        product=body.product,
        quantity=body.quantity,
        limit_price=limit,
        trigger_price=trigger,
        stop_loss_price=body.stop_loss_price,
        target_price=body.target_price,
        status=PENDING,
        reserved=reserve,
        placed_at=now,
        closes_position=closes,
    )
    session.add(order)
    await session.flush()
    if fills_now:
        await execute_fill(
            session, account, order, ltp, now, after_hours=not is_open, name=quote.name
        )
    return order


async def execute_fill(
    session: AsyncSession,
    account: Account,
    order: Order,
    price: Decimal,
    at: datetime,
    *,
    after_hours: bool = False,
    name: str = "",
) -> bool:
    """Apply a fill to the account and position; cancel the order if it cannot apply."""
    quantity = order.quantity
    position = await open_position(session, order.user_id, order.symbol, order.product)
    others = await pending_orders(session, order.user_id)
    reserved_elsewhere = sum(
        (other.reserved for other in others if other.id != order.id), Decimal(0)
    )

    if order.closes_position:
        wanted = LONG if order.side == "SELL" else SHORT
        if position is None or position.direction != wanted:
            cancel(order, "The position was already closed.")
            return False
        if quantity > position.quantity:
            cancel(order, "The position is smaller than the order.")
            return False
    else:
        cost = money(price * quantity)
        if cost > account.cash - reserved_elsewhere:
            cancel(order, "Not enough cash when the order executed.")
            return False

    pnl = Decimal(0)
    if order.closes_position and position is not None:
        long = position.direction == LONG
        pnl = money(
            ((price - position.avg_entry) if long else (position.avg_entry - price))
            * quantity
        )
        principal = money(position.avg_entry * quantity)
        account.cash += money(price * quantity) if long else principal + pnl
        position.quantity -= quantity
        position.exit_qty += quantity
        position.exit_value += money(price * quantity)
        position.realized_pnl += pnl
        if position.quantity == 0:
            position.status = CLOSED
            position.closed_at = at
    else:
        account.cash -= money(price * quantity)
        direction = LONG if order.side == "BUY" else SHORT
        if position is None:
            position = Position(
                id=uuid4(),
                user_id=order.user_id,
                symbol=order.symbol,
                name=name or order.symbol,
                product=order.product,
                direction=direction,
                status=OPEN,
                quantity=quantity,
                avg_entry=price,
                entry_qty=quantity,
                entry_value=money(price * quantity),
                exit_qty=0,
                exit_value=Decimal(0),
                realized_pnl=Decimal(0),
                opened_at=at,
            )
            session.add(position)
        else:
            held = position.quantity
            position.avg_entry = (
                (position.avg_entry * held + price * quantity) / (held + quantity)
            ).quantize(Decimal("0.0001"))
            position.quantity = held + quantity
            position.entry_qty += quantity
            position.entry_value += money(price * quantity)
        if order.stop_loss_price is not None:
            position.stop_loss_price = order.stop_loss_price
        if order.target_price is not None:
            position.target_price = order.target_price

    assert position is not None
    # Without ORM relationships the unit of work cannot order these inserts.
    await session.flush()
    order.status = FILLED
    order.filled_price = price
    order.filled_at = at
    order.after_hours = after_hours
    order.reserved = Decimal(0)
    order.position_id = position.id
    session.add(
        Fill(
            id=uuid4(),
            user_id=order.user_id,
            order_id=order.id,
            position_id=position.id,
            symbol=order.symbol,
            side=order.side,
            product=order.product,
            quantity=quantity,
            price=price,
            realized_pnl=pnl,
            filled_at=at,
            after_hours=after_hours,
        )
    )
    await session.flush()
    return True


def cancel(order: Order, note: str) -> None:
    order.status = CANCELLED
    order.reserved = Decimal(0)
    order.note = note


async def cancel_order(
    session: AsyncSession,
    user_id: UUID,
    order_id: UUID,
    completed: Sequence[Chapter],
    now: datetime,
) -> Order:
    require_feature("advanced_orders", completed)
    account = await get_or_create_account(session, user_id)
    await reconcile(session, user_id, now, account)
    order = await session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise reject("Order not found.", 404)
    if order.status != PENDING:
        raise reject(f"That order is already {order.status.lower()}.", 409)
    cancel(order, "Cancelled by you.")
    return order


async def modify_order(
    session: AsyncSession,
    user_id: UUID,
    order_id: UUID,
    change: OrderChange,
    completed: Sequence[Chapter],
    now: datetime,
) -> Order:
    require_feature("advanced_orders", completed)
    account = await get_or_create_account(session, user_id)
    await reconcile(session, user_id, now, account)
    order = await session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise reject("Order not found.", 404)
    if order.status != PENDING:
        raise reject(f"That order is already {order.status.lower()}.", 409)

    quantity = change.quantity or order.quantity
    limit = change.limit_price if change.limit_price is not None else order.limit_price
    trigger = (
        change.trigger_price if change.trigger_price is not None else order.trigger_price
    )
    quote = await quotes.get_quote(order.symbol)
    check_prices(order.order_type, order.side, limit, trigger, quote.price)

    pending = await pending_orders(session, user_id)
    if order.closes_position:
        position = await open_position(session, user_id, order.symbol, order.product)
        if position is None or quantity > _free_quantity(
            position, pending, order.side, exclude=order.id
        ):
            raise reject("That quantity is more than the position can cover.")
        reserve = Decimal(0)
    else:
        reserve = money(estimated_price(order.order_type, trigger, limit, quote.price) * quantity)
        headroom = available_cash(account, pending) + order.reserved
        if reserve > headroom:
            raise reject(
                f"Not enough cash: this order needs {reserve} but only {headroom} "
                "is available."
            )

    if trigger != order.trigger_price:
        order.triggered_at = None
    order.quantity = quantity
    order.limit_price = limit
    order.trigger_price = trigger
    order.reserved = reserve
    return order


async def reconcile(
    session: AsyncSession, user_id: UUID, now: datetime, account: Account | None = None
) -> None:
    """Settle pending orders and intraday positions against price history."""
    account = account or await get_or_create_account(session, user_id)
    pending = await pending_orders(session, user_id)
    by_symbol: dict[str, list[Order]] = defaultdict(list)
    for order in pending:
        by_symbol[order.symbol].append(order)

    for symbol, orders in by_symbol.items():
        since = min(aware(order.placed_at) for order in orders)
        try:
            history = await quotes.get_candles(symbol, since, now)
        except HTTPException:
            logger.warning("Skipping reconciliation for %s: no price history", symbol)
            continue
        for order in orders:
            await _settle(session, account, order, history, now)
    await _square_off(session, account, now)
    await session.flush()


def _usable(order: Order, history: quotes.Candles) -> list[Candle]:
    placed = aware(order.placed_at)
    if history.daily:
        candles = [
            candle
            for candle in history.items
            if ist_date(candle.start) > ist_date(placed)
        ]
    else:
        candles = [candle for candle in history.items if candle.start >= placed]
    if order.triggered_at is not None:
        triggered = aware(order.triggered_at)
        candles = [candle for candle in candles if candle.start > triggered]
    if order.product == "MIS":
        cutoff = at_ist(ist_date(placed), SQUARE_OFF)
        candles = [candle for candle in candles if candle.start < cutoff]
    return candles


async def _settle(
    session: AsyncSession,
    account: Account,
    order: Order,
    history: quotes.Candles,
    now: datetime,
) -> None:
    candles = _usable(order, history)
    outcome: Execution | Triggered | None
    if order.order_type == "LIMIT" or order.triggered_at is not None:
        assert order.limit_price is not None
        outcome = limit_execution(order.side, order.limit_price, candles)
    else:
        assert order.trigger_price is not None
        outcome = stop_execution(
            order.side,
            order.trigger_price,
            order.limit_price if order.order_type == "SL" else None,
            candles,
        )
    if isinstance(outcome, Execution):
        await execute_fill(
            session, account, order, outcome.price, outcome.at, name=history.name
        )
    elif isinstance(outcome, Triggered):
        order.triggered_at = outcome.at
    elif order.product == "MIS":
        cutoff = at_ist(ist_date(aware(order.placed_at)), SQUARE_OFF)
        if now >= cutoff:
            cancel(order, "Intraday order expired at the 15:20 IST square-off.")


def square_off_price(history: quotes.Candles, day_cutoff: datetime) -> Decimal | None:
    """Price at 15:20 IST on the cutoff's day: the last candle that starts before it."""
    day = ist_date(day_cutoff)
    same_day = [candle for candle in history.items if ist_date(candle.start) == day]
    if not history.daily:
        same_day = [candle for candle in same_day if candle.start < day_cutoff]
    return same_day[-1].close if same_day else None


async def _square_off(session: AsyncSession, account: Account, now: datetime) -> None:
    rows = await session.scalars(
        select(Position).where(
            Position.user_id == account.user_id,
            Position.product == "MIS",
            Position.status == OPEN,
        )
    )
    for position in list(rows):
        cutoff = at_ist(ist_date(aware(position.opened_at)), SQUARE_OFF)
        if now < cutoff:
            continue
        try:
            history = await quotes.get_candles(
                position.symbol, aware(position.opened_at), now
            )
        except HTTPException:
            logger.warning("Cannot square off %s yet: no price history", position.symbol)
            continue
        price = square_off_price(history, cutoff)
        if price is None:
            continue
        order = Order(
            id=uuid4(),
            user_id=position.user_id,
            client_order_id=f"squareoff-{position.id}",
            symbol=position.symbol,
            side="SELL" if position.direction == LONG else "BUY",
            order_type="MARKET",
            product="MIS",
            quantity=position.quantity,
            status=PENDING,
            reserved=Decimal(0),
            placed_at=cutoff,
            closes_position=True,
            note="Auto square-off at 15:20 IST.",
        )
        session.add(order)
        await session.flush()
        await execute_fill(session, account, order, price, cutoff)
        order.note = "Auto square-off at 15:20 IST."


def entry_price(order: Order, ltp: Decimal) -> Decimal:
    return price_of(estimated_price(order.order_type, order.trigger_price, order.limit_price, ltp))
