"""Load the reviewed concept list into the database.

Usage: ``python -m mastery.seed [path/to/concepts.json]``. Safe to re-run. Concepts
are matched by slug, so edits update in place. A concept missing from the file is
deleted, together with any learner progress recorded against it.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.models import (
    Concept,
    ConceptChapter,
    ConceptState,
    QuestionConcept,
    ReviewAttempt,
)
from infrastructure.database.session import session_factory

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "concepts.json"
NAME_LIMIT = 120
DESCRIPTION_LIMIT = 400


@dataclass(frozen=True)
class Entry:
    module_no: int
    name: str
    description: str
    chapters: tuple[tuple[int, int], ...]

    @property
    def slug(self) -> str:
        return slugify(self.module_no, self.name)


@dataclass(frozen=True)
class SeedResult:
    created: int = 0
    updated: int = 0
    removed: int = 0


def slugify(module_no: int, name: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"m{module_no}-{words}"[:120]


def parse_entries(raw: object) -> list[Entry]:
    """Validate a list of {module, name, description, chapters: [n, ...]} objects."""
    if not isinstance(raw, list):
        raise ValueError("concepts file must be a JSON list")
    entries: list[Entry] = []
    seen: set[str] = set()
    for item in cast("list[Any]", raw):
        if not isinstance(item, dict):
            raise ValueError("each concept must be an object")
        data = cast("dict[str, Any]", item)
        module_no = data.get("module")
        name = str(data.get("name", "")).strip()
        if not isinstance(module_no, int) or not name or len(name) > NAME_LIMIT:
            raise ValueError(f"concept {name!r} needs an integer module and a name")
        chapters = data.get("chapters")
        if not isinstance(chapters, list) or not chapters:
            raise ValueError(f"{name!r} needs a non-empty list of chapters")
        numbers = cast("list[Any]", chapters)
        if not all(isinstance(n, int) and n > 0 for n in numbers):
            raise ValueError(f"{name!r} has an invalid chapter number")
        slug = slugify(module_no, name)
        if slug in seen:
            raise ValueError(f"duplicate concept {name!r} in module {module_no}")
        seen.add(slug)
        description = str(data.get("description", "")).strip()[:DESCRIPTION_LIMIT]
        ordered = tuple(sorted({(module_no, int(n)) for n in numbers}))
        entries.append(Entry(module_no, name, description, ordered))
    return entries


async def _sync_chapters(
    session: AsyncSession, concept_id: UUID, chapters: tuple[tuple[int, int], ...]
) -> None:
    existing = list(
        await session.scalars(
            select(ConceptChapter).where(ConceptChapter.concept_id == concept_id)
        )
    )
    wanted = set(chapters)
    for row in existing:
        if (row.module_no, row.chapter_no) not in wanted:
            await session.delete(row)
    present = {(row.module_no, row.chapter_no) for row in existing}
    for module_no, chapter_no in chapters:
        if (module_no, chapter_no) not in present:
            session.add(
                ConceptChapter(
                    concept_id=concept_id, module_no=module_no, chapter_no=chapter_no
                )
            )
    await session.flush()


async def _remove(session: AsyncSession, concept_ids: list[UUID]) -> None:
    if not concept_ids:
        return
    await session.execute(
        delete(ReviewAttempt).where(ReviewAttempt.concept_id.in_(concept_ids))
    )
    await session.execute(
        delete(ConceptState).where(ConceptState.concept_id.in_(concept_ids))
    )
    await session.execute(
        delete(QuestionConcept).where(QuestionConcept.concept_id.in_(concept_ids))
    )
    await session.execute(
        delete(ConceptChapter).where(ConceptChapter.concept_id.in_(concept_ids))
    )
    await session.execute(delete(Concept).where(Concept.id.in_(concept_ids)))


async def seed(session: AsyncSession, raw: object) -> SeedResult:
    entries = parse_entries(raw)
    wanted = {entry.slug for entry in entries}
    current = {c.slug: c for c in await session.scalars(select(Concept))}
    created = updated = 0
    for entry in entries:
        concept = current.get(entry.slug)
        if concept is None:
            concept = Concept(
                slug=entry.slug,
                name=entry.name,
                module_no=entry.module_no,
                description=entry.description,
            )
            session.add(concept)
            await session.flush()
            created += 1
        elif (concept.name, concept.module_no, concept.description) != (
            entry.name,
            entry.module_no,
            entry.description,
        ):
            concept.name = entry.name
            concept.module_no = entry.module_no
            concept.description = entry.description
            updated += 1
        await _sync_chapters(session, concept.id, entry.chapters)
    stale = [c.id for slug, c in current.items() if slug not in wanted]
    await _remove(session, stale)
    await session.commit()
    return SeedResult(created=created, updated=updated, removed=len(stale))


async def main(path: Path) -> None:
    raw = json.loads(path.read_text(encoding="utf-8"))
    async with session_factory()() as session:
        result = await seed(session, raw)
    print(
        f"Concepts from {path}: {result.created} created, "
        f"{result.updated} updated, {result.removed} removed."
    )


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH))
