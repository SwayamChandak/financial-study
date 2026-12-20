"""Create the paper-trading accounts, positions, orders, fills, and reviews."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column[sa.DateTime]]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"],
        ["users.id"],
        name=f"fk_{table}_user_id_users",
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cash", sa.Numeric(16, 2), nullable=False),
        sa.Column("benchmark_start", sa.Numeric(14, 2), nullable=True),
        *_timestamps(),
        _user_fk("accounts"),
        sa.PrimaryKeyConstraint("user_id", name="pk_accounts"),
    )
    op.create_table(
        "positions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("direction", sa.String(length=5), nullable=False),
        sa.Column("status", sa.String(length=6), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("avg_entry", sa.Numeric(14, 4), nullable=False),
        sa.Column("entry_qty", sa.Integer(), nullable=False),
        sa.Column("entry_value", sa.Numeric(16, 2), nullable=False),
        sa.Column("exit_qty", sa.Integer(), nullable=False),
        sa.Column("exit_value", sa.Numeric(16, 2), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(16, 2), nullable=False),
        sa.Column("stop_loss_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("target_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "quantity >= 0", name="ck_positions_quantity_non_negative"
        ),
        _user_fk("positions"),
        sa.PrimaryKeyConstraint("id", name="pk_positions"),
    )
    op.create_index("ix_positions_user_status", "positions", ["user_id", "status"])
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("client_order_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=4), nullable=False),
        sa.Column("order_type", sa.String(length=8), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("limit_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("trigger_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("stop_loss_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("target_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("reserved", sa.Numeric(16, 2), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("placed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filled_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("after_hours", sa.Boolean(), nullable=False),
        sa.Column("closes_position", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=160), nullable=True),
        sa.Column("position_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
        _user_fk("orders"),
        sa.ForeignKeyConstraint(
            ["position_id"],
            ["positions.id"],
            name="fk_orders_position_id_positions",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_orders"),
        sa.UniqueConstraint(
            "user_id", "client_order_id", name="uq_orders_user_client"
        ),
    )
    op.create_index("ix_orders_user_status", "orders", ["user_id", "status"])
    op.create_table(
        "fills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("position_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=4), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(14, 4), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(16, 2), nullable=False),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("after_hours", sa.Boolean(), nullable=False),
        _user_fk("fills"),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name="fk_fills_order_id_orders",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["position_id"],
            ["positions.id"],
            name="fk_fills_position_id_positions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fills"),
    )
    op.create_index("ix_fills_user_filled_at", "fills", ["user_id", "filled_at"])
    op.create_table(
        "trade_reviews",
        sa.Column("position_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        _user_fk("trade_reviews"),
        sa.ForeignKeyConstraint(
            ["position_id"],
            ["positions.id"],
            name="fk_trade_reviews_position_id_positions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("position_id", name="pk_trade_reviews"),
    )


def downgrade() -> None:
    op.drop_table("trade_reviews")
    op.drop_index("ix_fills_user_filled_at", table_name="fills")
    op.drop_table("fills")
    op.drop_index("ix_orders_user_status", table_name="orders")
    op.drop_table("orders")
    op.drop_index("ix_positions_user_status", table_name="positions")
    op.drop_table("positions")
    op.drop_table("accounts")
