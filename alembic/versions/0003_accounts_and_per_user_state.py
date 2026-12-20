"""Add login accounts and make progress, completion, and watchlist per user."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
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


def upgrade() -> None:
    """Replace the unused ownership scaffolding and the shared watchlist."""
    # Nothing read or wrote these rows before accounts existed.
    op.execute("DELETE FROM study_progresses")
    op.execute("DELETE FROM user_sessions")
    op.execute("DELETE FROM users")

    op.add_column("users", sa.Column("username", sa.String(length=32), nullable=False))
    op.add_column(
        "users", sa.Column("password_hash", sa.String(length=255), nullable=False)
    )
    op.create_unique_constraint("uq_users_username", "users", ["username"])

    op.add_column(
        "user_sessions", sa.Column("token_hash", sa.String(length=64), nullable=False)
    )
    op.add_column(
        "user_sessions",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_unique_constraint(
        "uq_user_sessions_token_hash", "user_sessions", ["token_hash"]
    )

    op.drop_constraint(
        "uq_study_progresses_session_id", "study_progresses", type_="unique"
    )
    op.drop_constraint(
        "fk_study_progresses_session_id_user_sessions",
        "study_progresses",
        type_="foreignkey",
    )
    op.drop_column("study_progresses", "session_id")
    op.add_column("study_progresses", sa.Column("user_id", sa.Uuid(), nullable=False))
    op.create_foreign_key(
        "fk_study_progresses_user_id_users",
        "study_progresses",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_study_progresses_user_id", "study_progresses", ["user_id"]
    )

    op.create_table(
        "chapter_completions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("module_no", sa.Integer(), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_chapter_completions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "module_no", "chapter_no", name="pk_chapter_completions"
        ),
    )

    # The old watchlist had no owner, so its rows cannot be assigned to anyone.
    op.drop_table("watchlist_stocks")
    op.create_table(
        "watchlist_stocks",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_watchlist_stocks_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "symbol", name="pk_watchlist_stocks"),
    )


def downgrade() -> None:
    """Restore the shared watchlist and session-keyed progress."""
    op.drop_table("watchlist_stocks")
    op.create_table(
        "watchlist_stocks",
        sa.Column("symbol", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        *_timestamps(),
    )
    op.drop_table("chapter_completions")

    op.execute("DELETE FROM study_progresses")
    op.drop_constraint(
        "uq_study_progresses_user_id", "study_progresses", type_="unique"
    )
    op.drop_constraint(
        "fk_study_progresses_user_id_users", "study_progresses", type_="foreignkey"
    )
    op.drop_column("study_progresses", "user_id")
    op.add_column(
        "study_progresses", sa.Column("session_id", sa.Uuid(), nullable=False)
    )
    op.create_foreign_key(
        "fk_study_progresses_session_id_user_sessions",
        "study_progresses",
        "user_sessions",
        ["session_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_study_progresses_session_id", "study_progresses", ["session_id"]
    )

    op.execute("DELETE FROM user_sessions")
    op.drop_constraint("uq_user_sessions_token_hash", "user_sessions", type_="unique")
    op.drop_column("user_sessions", "expires_at")
    op.drop_column("user_sessions", "token_hash")

    op.execute("DELETE FROM users")
    op.drop_constraint("uq_users_username", "users", type_="unique")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "username")
