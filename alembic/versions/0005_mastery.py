"""Create concepts, stored questions, and per-learner spaced-repetition state."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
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


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=f"fk_{table}_{column}_{target}",
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "concepts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("module_no", sa.Integer(), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_concepts"),
        sa.UniqueConstraint("slug", name="uq_concepts_slug"),
    )
    op.create_index("ix_concepts_chapter", "concepts", ["module_no", "chapter_no"])

    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("module_no", sa.Integer(), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("correct_answer", sa.String(length=1), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_questions"),
        sa.UniqueConstraint("content_hash", name="uq_questions_content_hash"),
    )
    op.create_index("ix_questions_chapter", "questions", ["module_no", "chapter_no"])

    op.create_table(
        "question_concepts",
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("concept_id", sa.Uuid(), nullable=False),
        _fk("question_concepts", "question_id", "questions"),
        _fk("question_concepts", "concept_id", "concepts"),
        sa.PrimaryKeyConstraint(
            "question_id", "concept_id", name="pk_question_concepts"
        ),
    )
    op.create_index("ix_question_concepts_concept", "question_concepts", ["concept_id"])

    op.create_table(
        "concept_states",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("concept_id", sa.Uuid(), nullable=False),
        sa.Column("ease", sa.Float(), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("repetitions", sa.Integer(), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        _fk("concept_states", "user_id", "users"),
        _fk("concept_states", "concept_id", "concepts"),
        sa.PrimaryKeyConstraint("user_id", "concept_id", name="pk_concept_states"),
    )

    op.create_table(
        "review_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("concept_id", sa.Uuid(), nullable=False),
        sa.Column("origin", sa.String(length=6), nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prior_ease", sa.Float(), nullable=False),
        sa.Column("prior_interval_days", sa.Integer(), nullable=False),
        sa.Column("prior_due_at", sa.DateTime(timezone=True), nullable=True),
        _fk("review_attempts", "user_id", "users"),
        _fk("review_attempts", "question_id", "questions"),
        _fk("review_attempts", "concept_id", "concepts"),
        sa.PrimaryKeyConstraint("id", name="pk_review_attempts"),
        sa.UniqueConstraint(
            "user_id",
            "batch_id",
            "question_id",
            "concept_id",
            name="uq_review_attempts_answer",
        ),
    )
    op.create_index(
        "ix_review_attempts_user_question",
        "review_attempts",
        ["user_id", "question_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_review_attempts_user_question", table_name="review_attempts")
    op.drop_table("review_attempts")
    op.drop_table("concept_states")
    op.drop_index("ix_question_concepts_concept", table_name="question_concepts")
    op.drop_table("question_concepts")
    op.drop_index("ix_questions_chapter", table_name="questions")
    op.drop_table("questions")
    op.drop_index("ix_concepts_chapter", table_name="concepts")
    op.drop_table("concepts")
