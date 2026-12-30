"""
Quiz service — generates and grades MCQs from seen Qdrant content.

Flow:
  1. Identify completed chapters via ``seen=True`` in Qdrant metadata.
  2. Apply weighted chapter selection based on user chat history and recency.
  3. Generate MCQs per selected chapter via LLM (parallelised).
  4. Cache the full quiz (with answers) in Redis for 1 hour for grading.
  5. On submission, grade from the cached quiz — no Qdrant / LLM needed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any, cast

import redis
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue
from langsmith import tracing_context  # pyright: ignore[reportUnknownVariableType]

from config.settings import settings
from ingestion.store import chapters_filter
from llm.credentials import resolve_selection
from llm.factory import get_chat_model
from llm.providers import LLMSelection
from mastery.text import normalise_question
from memory import memory_service

logger = logging.getLogger(__name__)

CACHE_TTL = 3600
_MAX_CHUNKS_PER_CHAPTER = 5
_MAX_SCROLLED_CHUNKS = 200
_FOCUS_CHUNKS = 3
_MAX_CONSECUTIVE_BATCH_FAILURES = 3
_CHAPTER_CONTENT_LIMIT = 3500


class QuizGenerationError(Exception):
    """Raised when quiz generation is not possible (e.g. no completed chapters)."""


class QuizNotFoundError(Exception):
    """Raised when the requested quiz_id does not exist or has expired."""


class QuizService:
    """Generate, cache, and grade MCQs based on seen Qdrant content."""

    def __init__(self) -> None:
        self._gen_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # LLM lazy init
    # ------------------------------------------------------------------

    def _get_llm(self, selection: LLMSelection | None = None) -> BaseChatModel:
        return get_chat_model(selection, max_tokens=4096)

    # ------------------------------------------------------------------
    # Redis helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _redis() -> redis.Redis:
        return redis.from_url(settings.redis_url, decode_responses=True)

    @staticmethod
    def _cache_key(quiz_id: str) -> str:
        return f"quiz:{quiz_id}"

    # ------------------------------------------------------------------
    # Completed chapters — Qdrant scroll
    # ------------------------------------------------------------------

    def _get_completed_chapters(self) -> list[tuple[int, int]]:
        """Return sorted (module_no, chapter_no) pairs where chunks have ``seen=True``.

        Results are sorted by module then chapter (ascending) so later
        entries correspond to more advanced content.
        """
        client = QdrantClient(url=settings.qdrant_url)
        scroll_filter = Filter(
            must=[
                FieldCondition(
                    key="metadata.seen",
                    match=MatchValue(value=True),
                )
            ]
        )

        chapters: set[tuple[int, int]] = set()
        offset: Any = None

        while True:
            records, next_offset = client.scroll(
                collection_name=settings.qdrant_collection,
                scroll_filter=scroll_filter,
                with_payload=True,
                with_vectors=False,
                limit=100,
                offset=offset,
            )
            for record in records:
                meta = (record.payload or {}).get("metadata", {})
                mod = meta.get("module_no")
                ch = meta.get("chapter_no")
                if mod is not None and ch is not None:
                    chapters.add((int(mod), int(ch)))

            if next_offset is None:
                break
            offset = next_offset

        print(
            f"[Quiz] Extracted {len(chapters)} completed chapters from Qdrant: {chapters}"
        )
        return sorted(chapters)

    # ------------------------------------------------------------------
    # User question topics — from Redis memory → Qdrant lookup
    # ------------------------------------------------------------------

    def _get_user_question_chapters(
        self,
        completed: list[tuple[int, int]],
        user_id: str | None = None,
    ) -> set[tuple[int, int]]:
        """Return the subset of *completed* chapters that match topics the
        user has asked questions about.

        Uses chat memory from Redis, filters out summary entries, and for
        each real user question performs a similarity search against seen
        Qdrant content.  Chapters that appear in the search results are
        considered "user-asked-about" chapters.
        """
        entries = memory_service.get_recent_memory(limit=100, user_id=user_id)
        questions = [
            e["question"]
            for e in entries
            if e.get("question") and e["question"] != "[SYSTEM SUMMARY]"
        ]

        if not questions:
            return set()

        client = QdrantClient(url=settings.qdrant_url)
        seen_filter = (
            chapters_filter(completed)
            if user_id
            else Filter(
                must=[
                    FieldCondition(
                        key="metadata.seen",
                        match=MatchValue(value=True),
                    )
                ]
            )
        )

        matched: set[tuple[int, int]] = set()
        completed_set = set(completed)

        for q in questions[:10]:
            try:
                results = client.search(
                    collection_name=settings.qdrant_collection,
                    query_text=q,
                    query_filter=seen_filter,
                    limit=2,
                )
            except Exception:
                continue

            for scored_point in results:
                meta = (scored_point.payload or {}).get("metadata", {})
                mod = meta.get("module_no")
                ch = meta.get("chapter_no")
                if mod is not None and ch is not None:
                    pair = (int(mod), int(ch))
                    if pair in completed_set:
                        matched.add(pair)

        return matched

    # ------------------------------------------------------------------
    # Chapter selection — weighted algorithm
    # ------------------------------------------------------------------

    @staticmethod
    def _select_chapters(
        completed: list[tuple[int, int]],
        question_chapters: set[tuple[int, int]],
        count: int,
    ) -> list[tuple[int, int]]:
        """Distribute *count* chapter picks across three weighted buckets.

        When the user has asked questions:
          - 40 % topic-matched chapters  (from *question_chapters*)
          - 30 % most recent chapters     (last 2 in *completed*)
          - 30 % random from the rest

        When no user questions exist:
          - 50 % last 2 chapters
          - 50 % from chapters before those
        """
        if not completed:
            raise QuizGenerationError(
                "No completed chapters found — study material first."
            )

        # Recent = last 2 completed chapters.
        recent_list = completed[-2:]
        recent = set(recent_list)

        if question_chapters:
            topic_target = max(1, round(count * 0.4))
            recent_target = max(1, round(count * 0.3))

            topic_pool = [c for c in completed if c in question_chapters]
            picks = _pick_distinct(topic_pool, topic_target)
            picks += _pick_distinct(
                [c for c in recent_list if c not in picks], recent_target
            )
            random_pool = [c for c in completed if c not in picks and c not in recent]
            picks += _pick_distinct(random_pool, count - len(picks))
        else:
            recent_target = max(1, round(count * 0.5))
            picks = _pick_distinct(recent_list, recent_target)
            before_pool = [c for c in completed if c not in picks and c not in recent]
            picks += _pick_distinct(before_pool, count - len(picks))

        # Fewer distinct chapters than requested: give extra questions from
        # already-picked chapters instead of repeating a chapter in the pick list.
        if len(picks) < count and picks:
            picks += _pick_with_repeats(picks, count - len(picks))

        return picks[:count]

    # ------------------------------------------------------------------
    # MCQ generation — one LLM call per unique chapter
    # ------------------------------------------------------------------

    def _generate_for_chapter(  # noqa: PLR0913
        self,
        module_no: int,
        chapter_no: int,
        question_count: int,
        selection: LLMSelection | None = None,
        concepts: list[str] | None = None,
        focus: str | None = None,
    ) -> list[dict]:
        """Generate *question_count* distinct MCQs from the chapter's Qdrant content.

        Batches of 2 are requested sequentially to avoid hitting output token
        limits. Each batch is told about questions already generated for this
        chapter, and any duplicate it still returns is dropped. When *concepts*
        is given, each question is tagged with 1-2 of them; *focus* forces a
        specific concept.
        """
        if question_count < 1:
            return []

        content = (
            self._fetch_chapter_content(module_no, chapter_no, focus)
            if focus
            else self._fetch_chapter_content(module_no, chapter_no)
        )
        if not content.strip():
            print(
                f"[Quiz] Empty content for Module {module_no}, Chapter {chapter_no} — skipping"
            )
            return []

        all_questions: list[dict] = []
        seen_keys: set[str] = set()
        remaining = question_count
        batch_size = 2
        failures = 0

        while remaining > 0 and failures < _MAX_CONSECUTIVE_BATCH_FAILURES:
            batch = min(remaining, batch_size)
            batch_result = self._generate_batch(
                module_no,
                chapter_no,
                batch,
                content,
                selection,
                existing=[str(q.get("question", "")) for q in all_questions],
                concepts=concepts,
                focus=focus,
            )
            fresh: list[dict] = []
            for q in batch_result:
                key = _normalise_question(str(q.get("question", "")))
                if key and key not in seen_keys:
                    seen_keys.add(key)
                    fresh.append(q)

            if fresh:
                all_questions.extend(fresh[:remaining])
                remaining = question_count - len(all_questions)
                failures = 0
            else:
                failures += 1
                if batch_size > 1:
                    # Fall back to 1 question at a time after a failed batch
                    print(
                        f"[Quiz] Batch of {batch} failed for M{module_no} Ch{chapter_no}, falling back to 1x1"
                    )
                    batch_size = 1

        if remaining > 0:
            print(
                f"[Quiz] Only {len(all_questions)}/{question_count} distinct questions for M{module_no} Ch{chapter_no}"
            )
        for question in all_questions:
            question["module_no"] = module_no
            question["chapter_no"] = chapter_no
        return all_questions

    def _generate_batch(
        self,
        module_no: int,
        chapter_no: int,
        batch_size: int,
        content: str,
        selection: LLMSelection | None = None,
        existing: list[str] | None = None,
        concepts: list[str] | None = None,
        focus: str | None = None,
    ) -> list[dict]:
        """Generate *batch_size* questions in a single LLM call."""
        if batch_size < 1:
            return []

        print(
            f"[Quiz] Generating {batch_size} questions for Module {module_no}, Chapter {chapter_no} …"
        )
        llm = self._get_llm(selection)

        avoid_block = ""
        if existing:
            listed = "\n".join(f"- {text}" for text in existing if text)
            avoid_block = (
                "6. Do NOT repeat or paraphrase these already-asked questions, and do not "
                "test the same fact as any of them:\n"
                f"{listed}\n"
            )

        concept_block = ""
        concept_example = ""
        if concepts:
            listed_concepts = "\n".join(f"- {name}" for name in concepts)
            concept_block = (
                '7. Include a "concepts" field: a JSON array with 1 or 2 names copied '
                "exactly from this list, naming what the question tests. Never invent "
                f"names:\n{listed_concepts}\n"
            )
            if focus:
                concept_block += (
                    f'8. Every question must test the concept "{focus}" and list it '
                    'first in "concepts".\n'
                )
            concept_example = f'    "concepts": ["{concepts[0]}"],\n'

        prompt = (
            f"You are a quiz generator for financial education. Based strictly on the "
            f"study material below (Module {module_no}, Chapter {chapter_no}), generate "
            f"exactly {batch_size} multiple-choice question(s). Keep your response concise "
            f"so the JSON stays complete.\n\n"
            f"Requirements:\n"
            f"1. Each question must be answerable from the provided material — do NOT use "
            f"external knowledge.\n"
            f"2. Each question has exactly 4 options labeled A, B, C, D.\n"
            f"3. One option is correct; the other three are plausible distractors.\n"
            f"4. Include a brief explanation of why the correct answer is right.\n"
            f'5. Include a "source" field with the value "Module {module_no}, Chapter {chapter_no}".\n'
            f"{avoid_block}{concept_block}\n"
            f"IMPORTANT — Output ONLY a valid JSON array. Each question must be an object "
            f"wrapped in {{curly braces}}, NOT in [square brackets].\n\n"
            f"Correct example:\n"
            f"[\n"
            f"  {{\n"
            f'    "question": "What is an IPO?",\n'
            f'    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},\n'
            f'    "correct_answer": "A",\n'
            f'    "explanation": "...",\n'
            f"{concept_example}"
            f'    "source": "Module {module_no}, Chapter {chapter_no}"\n'
            f"  }}\n"
            f"]\n\n"
            f"Wrong examples (do NOT do this):\n"
            f'1. ["question": "...", "options": {{...}}, "correct_answer": "..."] — using [ ] instead of {{ }}\n'
            f'2. {{"question": "..."}} {{"question": "..."}} — separate objects not inside an array\n\n'
            f"Study material:\n{content}"
        )

        try:
            # ThreadPoolExecutor does not inherit the request's tracing context.
            with tracing_context(enabled=False if selection else None):
                response = llm.invoke(
                    [
                        SystemMessage(
                            content="You are a precise quiz generator that outputs only valid JSON."
                        ),
                        HumanMessage(content=prompt),
                    ]
                )
            raw = response.text.strip()
            print(
                f"[Quiz] LLM raw response for M{module_no} Ch{chapter_no}:\n{raw[:500]}"
            )
            questions = _extract_json_array(raw)
            if questions is None:
                print(
                    f"[Quiz] Failed to parse JSON for M{module_no} Ch{chapter_no} — retrying with 1 question"
                )
                return []
            if not isinstance(questions, list):
                print(
                    f"[Quiz] LLM did not return a list — got {type(questions).__name__}"
                )
                return []
            kept = [q for q in questions[:batch_size] if isinstance(q, dict)]
            if concepts:
                for question in kept:
                    question["concepts"] = _clean_concepts(
                        question.get("concepts"), concepts, focus
                    )
            return kept
        except Exception as exc:
            logger.error(
                "LLM quiz generation failed for M%s Ch%s: %s",
                module_no,
                chapter_no,
                type(exc).__name__,
            )
            return []

    @staticmethod
    def _fetch_chapter_content(
        module_no: int, chapter_no: int, focus: str | None = None
    ) -> str:
        """Concatenate and truncate chunks for the given chapter.

        With *focus*, read the whole chapter and keep the chunks that discuss that
        concept, so later parts of a long chapter can still be quizzed.
        """
        limit = _MAX_SCROLLED_CHUNKS if focus else _MAX_CHUNKS_PER_CHAPTER
        client = QdrantClient(url=settings.qdrant_url)
        scroll_filter = Filter(
            must=[
                FieldCondition(
                    key="metadata.module_no", match=MatchValue(value=module_no)
                ),
                FieldCondition(
                    key="metadata.chapter_no", match=MatchValue(value=chapter_no)
                ),
            ]
        )

        texts: list[str] = []
        offset: Any = None

        while len(texts) < limit:
            records, next_offset = client.scroll(
                collection_name=settings.qdrant_collection,
                scroll_filter=scroll_filter,
                with_payload=True,
                with_vectors=False,
                limit=20,
                offset=offset,
            )
            for record in records:
                payload = record.payload or {}
                texts.append(payload.get("page_content", ""))
                if len(texts) >= limit:
                    break
            if next_offset is None:
                break
            offset = next_offset

        if focus:
            texts = _chunks_about(texts, focus)
        combined = "\n\n".join(texts)
        return combined[:_CHAPTER_CONTENT_LIMIT]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def generate_quiz(
        self,
        count: int = 10,
        llm_session_id: str | None = None,
        user_id: str | None = None,
        completed_chapters: list[tuple[int, int]] | None = None,
        concepts_by_chapter: dict[tuple[int, int], list[str]] | None = None,
    ) -> dict[str, object]:
        """Generate, cache, and return a quiz.

        Returns the quiz *without* correct answers for client display.
        The full quiz (with answers) is cached in Redis for grading.
        """
        async with self._gen_lock:
            return await asyncio.to_thread(
                self._generate_quiz_sync,
                count,
                llm_session_id,
                user_id,
                completed_chapters,
                concepts_by_chapter,
            )

    async def generate_for_concepts(
        self,
        targets: list[tuple[int, int, str]],
        concepts_by_chapter: dict[tuple[int, int], list[str]],
        llm_session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Generate one question per (module, chapter, concept) target.

        Questions come back with answers and a ``concepts`` list that starts with
        the target concept. Targets that fail to generate are simply missing.
        """
        async with self._gen_lock:
            return await asyncio.to_thread(
                self._generate_for_concepts_sync,
                targets,
                concepts_by_chapter,
                llm_session_id,
            )

    def _generate_for_concepts_sync(
        self,
        targets: list[tuple[int, int, str]],
        concepts_by_chapter: dict[tuple[int, int], list[str]],
        llm_session_id: str | None,
    ) -> list[dict[str, Any]]:
        selection = resolve_selection(llm_session_id)

        def one(target: tuple[int, int, str]) -> list[dict]:
            module_no, chapter_no, name = target
            return self._generate_for_chapter(
                module_no,
                chapter_no,
                1,
                selection,
                concepts=concepts_by_chapter.get((module_no, chapter_no), [name]),
                focus=name,
            )

        with ThreadPoolExecutor(max_workers=min(5, len(targets) or 1)) as pool:
            batches = list(pool.map(one, targets))
        return cast("list[dict[str, Any]]", [q for batch in batches for q in batch])

    def _generate_quiz_sync(
        self,
        count: int,
        llm_session_id: str | None = None,
        user_id: str | None = None,
        completed_chapters: list[tuple[int, int]] | None = None,
        concepts_by_chapter: dict[tuple[int, int], list[str]] | None = None,
    ) -> dict[str, object]:
        selection = resolve_selection(llm_session_id)
        completed = (
            sorted(completed_chapters)
            if completed_chapters is not None
            else self._get_completed_chapters()
        )
        if not completed:
            raise QuizGenerationError(
                "No completed chapters found — study some material first."
            )

        question_chapters = self._get_user_question_chapters(completed, user_id)
        selected = self._select_chapters(completed, question_chapters, count)

        # Count how many questions per chapter
        per_chapter: dict[tuple[int, int], int] = {}
        for ch in selected:
            per_chapter[ch] = per_chapter.get(ch, 0) + 1

        # Generate questions in parallel per chapter
        from concurrent.futures import ThreadPoolExecutor, as_completed

        with ThreadPoolExecutor(max_workers=min(5, len(per_chapter) or 1)) as pool:
            fut_map = {
                pool.submit(
                    self._generate_for_chapter,
                    m,
                    c,
                    n,
                    selection,
                    concepts=(concepts_by_chapter or {}).get((m, c)),
                ): (m, c)
                for (m, c), n in per_chapter.items()
            }
            raw_questions: list[dict] = []
            for future in as_completed(fut_map):
                raw_questions.extend(future.result())

        # Drop duplicates across chapters (same normalised question text).
        all_questions: list[dict] = []
        seen_keys: set[str] = set()
        for q in raw_questions:
            key = _normalise_question(str(q.get("question", "")))
            if key and key not in seen_keys:
                seen_keys.add(key)
                all_questions.append(q)

        if not all_questions:
            raise QuizGenerationError(
                "Failed to generate any questions — LLM error or empty content."
            )

        # Assign IDs and remove correct_answer from the public version
        public_questions: list[dict] = []
        for idx, q in enumerate(all_questions, start=1):
            q["id"] = idx
            public_q = {
                "id": idx,
                "question": q.get("question", ""),
                "options": q.get("options", {}),
            }
            public_questions.append(public_q)

        quiz_id = str(uuid.uuid4())
        created = datetime.now(UTC).isoformat()

        full_quiz = {
            "quiz_id": quiz_id,
            "user_id": user_id,
            "created_at": created,
            "total_questions": len(all_questions),
            "questions": all_questions,
        }
        public_quiz: dict[str, object] = {
            "quiz_id": quiz_id,
            "created_at": created,
            "total_questions": len(public_questions),
            "questions": public_questions,
        }

        # Cache full quiz (with answers) for grading
        client = self._redis()
        client.setex(self._cache_key(quiz_id), CACHE_TTL, json.dumps(full_quiz))

        print(f"[Quiz] Quiz {quiz_id} ready — {len(all_questions)} questions")
        logger.info("Quiz %s generated — %d questions", quiz_id, len(all_questions))
        return public_quiz

    def get_quiz(self, quiz_id: str) -> dict:
        """Retrieve the cached full quiz (with answers, for grading)."""
        client = self._redis()
        raw = client.get(self._cache_key(quiz_id))
        if raw is None:
            raise QuizNotFoundError(f"Quiz {quiz_id} not found or has expired.")
        return json.loads(raw)

    async def submit_quiz(
        self,
        quiz_id: str,
        answers: dict[str, str],
        user_id: str | None = None,
    ) -> dict[str, object]:
        """Grade a submitted quiz using the cached data.

        Returns score, per-question results with correct answers and
        explanations — no Qdrant or LLM calls are made.
        """
        full = await asyncio.to_thread(self.get_quiz, quiz_id)
        if user_id is not None and full.get("user_id") != user_id:
            raise QuizNotFoundError(f"Quiz {quiz_id} not found or has expired.")
        questions = full["questions"]

        results: list[dict] = []
        correct_count = 0

        for q in questions:
            qid = str(q["id"])
            user_answer = answers.get(qid, "")
            correct = q.get("correct_answer", "")
            is_correct = user_answer.strip().upper() == correct.strip().upper()

            if is_correct:
                correct_count += 1

            results.append(
                {
                    "question_id": qid,
                    "question": q.get("question", ""),
                    "options": q.get("options", {}),
                    "user_answer": user_answer,
                    "correct_answer": correct,
                    "is_correct": is_correct,
                    "explanation": q.get("explanation", ""),
                    "source": q.get("source", ""),
                    "concepts": q.get("concepts", []),
                    "module_no": q.get("module_no"),
                    "chapter_no": q.get("chapter_no"),
                }
            )

        total = len(questions)
        return {
            "quiz_id": quiz_id,
            "score": f"{correct_count}/{total}",
            "percentage": round((correct_count / total) * 100) if total else 0,
            "results": results,
        }


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------


def _pick_distinct(pool: list[tuple[int, int]], n: int) -> list[tuple[int, int]]:
    """Pick up to *n* distinct chapters from *pool* at random (no repeats)."""
    import random

    shuffled = list(pool)
    random.shuffle(shuffled)
    return shuffled[:n]


def _pick_with_repeats(picks: list[tuple[int, int]], n: int) -> list[tuple[int, int]]:
    """Return *n* extra chapter slots drawn round-robin from already-picked chapters."""
    return [picks[i % len(picks)] for i in range(n)]


_normalise_question = normalise_question


def _chunks_about(texts: list[str], focus: str) -> list[str]:
    """Pick the chunks that discuss *focus*, in reading order.

    Falls back to the opening chunks when nothing mentions the concept.
    """
    phrase = focus.lower()
    words = {w for w in re.split(r"[^a-z0-9]+", phrase) if len(w) > 2}

    def score(text: str) -> int:
        lowered = text.lower()
        tokens = set(re.split(r"[^a-z0-9]+", lowered))
        return lowered.count(phrase) * 3 + len(words & tokens)

    ranked = sorted(range(len(texts)), key=lambda i: score(texts[i]), reverse=True)
    best = sorted(i for i in ranked[:_FOCUS_CHUNKS] if score(texts[i]) > 0)
    if not best:
        return texts[:_MAX_CHUNKS_PER_CHAPTER]
    return [texts[i] for i in best]


def _clean_concepts(raw: object, allowed: list[str], focus: str | None) -> list[str]:
    """Keep at most two LLM-chosen concepts that exist in *allowed*.

    The *focus* concept, when given, is always first so targeted questions are
    tracked against the concept they were generated for.
    """
    by_key = {name.lower(): name for name in allowed}
    picked: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            name = by_key.get(str(item).strip().lower())
            if name and name not in picked:
                picked.append(name)
    if focus:
        picked = [focus] + [name for name in picked if name != focus]
    return picked[:2]


def _extract_json_array(text: str) -> list | None:
    """Try multiple strategies to extract a JSON array from LLM output.

    1. Strip markdown code fences, then parse directly.
    2. Find the outermost ``[...]`` block and parse it.
    3. Find the first balanced ``[...]`` block.
    4. Collect all top-level ``{...}`` objects and wrap them in an array.
    Returns ``None`` when all strategies fail.
    """
    text = text.strip()

    # Strategy 1 — strip code fences and try direct parse
    cleaned = _strip_code_fences(text)
    result = _try_parse(cleaned)
    if result is not None:
        return result

    # Strategy 2 — find the outermost [...] block
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        result = _try_parse(candidate)
        if result is not None:
            return result

    # Strategy 3 — find first balanced [...] block
    brace_depth = 0
    for i, ch in enumerate(text):
        if ch == "[":
            if brace_depth == 0:
                start = i
            brace_depth += 1
        elif ch == "]":
            brace_depth -= 1
            if brace_depth == 0:
                candidate = text[start : i + 1]
                result = _try_parse(candidate)
                if result is not None:
                    return result

    # Strategy 4 — collect all top-level {...} objects and wrap in array
    # Handles case where LLM outputs separate objects without array wrapper.
    objects: list[str] = []
    depth = 0
    obj_start = -1
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                obj_start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and obj_start != -1:
                objects.append(text[obj_start : i + 1])
                obj_start = -1
    if len(objects) > 1:
        wrapped = "[" + ",".join(objects) + "]"
        result = _try_parse(wrapped)
        if result is not None:
            return result

    return None


def _strip_code_fences(text: str) -> str:
    """Remove markdown code fences and leading/trailing prose from LLM output."""
    text = text.strip()

    # Remove leading fenced code block marker (```json, ```, etc.)
    fence_start = text.find("```")
    if fence_start != -1:
        after_fence = text[fence_start + 3 :]
        first_nl = after_fence.find("\n")
        text = after_fence[first_nl + 1 :] if first_nl != -1 else after_fence

    # Remove trailing fence
    text = text.removesuffix("```")

    return text.strip()


def _try_parse(text: str) -> list | None:
    """Attempt to ``json.loads`` *text*, with trailing-comma workaround and
    bracket-correction fallback for LLMs that confuse ``[...]`` with ``{...}``."""

    def _attempt(t: str) -> list | None:
        try:
            parsed = json.loads(t)
            return parsed if isinstance(parsed, list) else None
        except json.JSONDecodeError:
            return None

    # Direct parse
    result = _attempt(text)
    if result is not None:
        return result

    # Trailing-comma fix
    import re as _re

    fixed = _re.sub(r",\s*([}\]])", r"\1", text)
    result = _attempt(fixed)
    if result is not None:
        return result

    # Bracket correction: some LLMs use [ "key": "value" ] instead of { "key": "value" }.
    # Detect objects wrapped in [...] (without inner {}) and swap the brackets.
    # Pattern: "key": value or "key": { ... } inside [...] — swap [→{ and ]→}.
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        # Heuristic: if the top-level content starts with a double-quote (a JSON key)
        # instead of a {, the wrong brackets were used.
        if inner and not inner.startswith("{"):
            swapped = "{" + inner + "}"
            result = _attempt(swapped)
            if result is not None:
                return result

    # Last resort: wrap each [...] object with {...}
    # Detect pattern: ["key": val] ["key": val] (multiple objects, each in [])
    # Strategy: find all [...] blocks, convert each to {...}, then wrap in outer [...]
    blocks: list[str] = []
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if ch == "[":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0 and start != -1:
                block = text[start + 1 : i]
                if block.strip() and not block.strip().startswith("{"):
                    blocks.append("{" + block + "}")
                start = -1
    if blocks:
        attempt = "[" + ",".join(blocks) + "]"
        result = _attempt(attempt)
        if result is not None:
            return result

    return None


quiz_service = QuizService()
