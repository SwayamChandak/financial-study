"""Relational entities for accounts, sessions, progress, and the watchlist."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.base import Base, TimestampMixin

STARTING_CAPITAL = Decimal("1000000.00")


class User(TimestampMixin, Base):
    """A learner account that owns progress, a watchlist, and trades."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)


class UserSession(TimestampMixin, Base):
    """A signed-in browser session; only the token's SHA-256 digest is stored."""

    __tablename__ = "user_sessions"
    __table_args__ = (Index("ix_user_sessions_user_id", "user_id"),)

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class StudyProgress(TimestampMixin, Base):
    """The next chapter a learner will be taught."""

    __tablename__ = "study_progresses"
    __table_args__ = (
        CheckConstraint(
            "current_module > 0", name="ck_study_progresses_module_positive"
        ),
        CheckConstraint(
            "current_chapter > 0", name="ck_study_progresses_chapter_positive"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    current_module: Mapped[int] = mapped_column(default=1, nullable=False)
    current_chapter: Mapped[int] = mapped_column(default=1, nullable=False)


class ChapterCompletion(Base):
    """A chapter whose teaching summary was delivered to a learner."""

    __tablename__ = "chapter_completions"

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    module_no: Mapped[int] = mapped_column(primary_key=True)
    chapter_no: Mapped[int] = mapped_column(primary_key=True)
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WatchlistStock(TimestampMixin, Base):
    """A stock saved to one learner's watchlist."""

    __tablename__ = "watchlist_stocks"

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Account(TimestampMixin, Base):
    """A learner's virtual cash balance and benchmark starting point."""

    __tablename__ = "accounts"

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    cash: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=STARTING_CAPITAL
    )
    benchmark_start: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))


class Position(TimestampMixin, Base):
    """One open or closed holding lifecycle for a symbol and product."""

    __tablename__ = "positions"
    __table_args__ = (
        Index("ix_positions_user_status", "user_id", "status"),
        CheckConstraint("quantity >= 0", name="ck_positions_quantity_non_negative"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    product: Mapped[str] = mapped_column(String(4), nullable=False)
    direction: Mapped[str] = mapped_column(String(5), nullable=False)
    status: Mapped[str] = mapped_column(String(6), nullable=False, default="OPEN")
    quantity: Mapped[int] = mapped_column(nullable=False)
    avg_entry: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    entry_qty: Mapped[int] = mapped_column(nullable=False, default=0)
    entry_value: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=Decimal(0)
    )
    exit_qty: Mapped[int] = mapped_column(nullable=False, default=0)
    exit_value: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=Decimal(0)
    )
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=Decimal(0)
    )
    stop_loss_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(TimestampMixin, Base):
    """A buy or sell instruction, from placement to fill or cancellation."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("user_id", "client_order_id", name="uq_orders_user_client"),
        Index("ix_orders_user_status", "user_id", "status"),
        CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    client_order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(4), nullable=False)
    order_type: Mapped[str] = mapped_column(String(8), nullable=False)
    product: Mapped[str] = mapped_column(String(4), nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    limit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    trigger_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    stop_loss_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING")
    reserved: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=Decimal(0)
    )
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    filled_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    filled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    after_hours: Mapped[bool] = mapped_column(nullable=False, default=False)
    closes_position: Mapped[bool] = mapped_column(nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(String(160))
    position_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("positions.id", ondelete="SET NULL")
    )


class Fill(Base):
    """One execution; the trade book is the list of a learner's fills."""

    __tablename__ = "fills"
    __table_args__ = (Index("ix_fills_user_filled_at", "user_id", "filled_at"),)

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    position_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("positions.id", ondelete="CASCADE"),
        nullable=False,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(4), nullable=False)
    product: Mapped[str] = mapped_column(String(4), nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), nullable=False, default=Decimal(0)
    )
    filled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    after_hours: Mapped[bool] = mapped_column(nullable=False, default=False)


class TradeReview(Base):
    """A stored AI review of one closed position."""

    __tablename__ = "trade_reviews"

    position_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("positions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
