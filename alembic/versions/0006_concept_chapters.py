"""Move each concept's chapters into their own table so a concept can span several."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "concept_chapters",
        sa.Column("concept_id", sa.Uuid(), nullable=False),
        sa.Column("module_no", sa.Integer(), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["concept_id"],
            ["concepts.id"],
            name="fk_concept_chapters_concept_id_concepts",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "concept_id", "module_no", "chapter_no", name="pk_concept_chapters"
        ),
    )
    op.create_index(
        "ix_concept_chapters_chapter", "concept_chapters", ["module_no", "chapter_no"]
    )
    op.execute(
        "INSERT INTO concept_chapters (concept_id, module_no, chapter_no) "
        "SELECT id, module_no, chapter_no FROM concepts"
    )
    op.drop_index("ix_concepts_chapter", table_name="concepts")
    op.drop_column("concepts", "chapter_no")


def downgrade() -> None:
    op.add_column("concepts", sa.Column("chapter_no", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE concepts SET chapter_no = ("
        "SELECT MIN(cc.chapter_no) FROM concept_chapters cc "
        "WHERE cc.concept_id = concepts.id)"
    )
    op.alter_column("concepts", "chapter_no", nullable=False)
    op.create_index("ix_concepts_chapter", "concepts", ["module_no", "chapter_no"])
    op.drop_index("ix_concept_chapters_chapter", table_name="concept_chapters")
    op.drop_table("concept_chapters")
