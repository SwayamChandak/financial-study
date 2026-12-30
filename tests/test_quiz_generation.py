"""Tests for quiz generation: chapter selection and duplicate removal."""

from __future__ import annotations

import pytest

from quiz import quiz_service as qs
from quiz.quiz_service import QuizService


def test_select_chapters_never_repeats_when_enough_distinct_chapters() -> None:
    completed = [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6)]

    picks = QuizService._select_chapters(completed, {(1, 1)}, 5)

    assert len(picks) == 5
    assert len(set(picks)) == 5


def test_select_chapters_fills_short_material_from_existing_chapters() -> None:
    completed = [(1, 1), (1, 2)]

    picks = QuizService._select_chapters(completed, set(), 10)

    assert len(picks) == 10
    assert set(picks) == {(1, 1), (1, 2)}


def test_normalise_question_ignores_case_punctuation_and_spacing() -> None:
    a = qs._normalise_question("What is an IPO?")
    b = qs._normalise_question("  what   is an ipo ")

    assert a == b


def test_generate_quiz_returns_fewer_when_material_is_short(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QuizService()
    monkeypatch.setattr(service, "_get_completed_chapters", lambda: [(1, 1)])
    monkeypatch.setattr(
        service, "_get_user_question_chapters", lambda _c, _u=None: set()
    )
    monkeypatch.setattr(service, "_fetch_chapter_content", lambda _m, _c: "content")
    monkeypatch.setattr(qs, "resolve_selection", lambda _sid: None)

    def fake_batch(
        module_no: int,
        chapter_no: int,
        batch_size: int,
        content: str,
        selection: object = None,
        existing: list[str] | None = None,
        concepts: list[str] | None = None,
        focus: str | None = None,
    ) -> list[dict]:
        # Always returns the same two questions, simulating an LLM that repeats itself.
        return [
            {"question": "What is a bond?", "options": {"A": "x"}},
            {"question": "What is equity?", "options": {"A": "x"}},
        ]

    monkeypatch.setattr(service, "_generate_batch", fake_batch)

    stored: dict[str, str] = {}

    class FakeRedis:
        def setex(self, key: str, ttl: int, value: str) -> None:
            stored[key] = value

    monkeypatch.setattr(QuizService, "_redis", staticmethod(lambda: FakeRedis()))

    quiz = service._generate_quiz_sync(10)

    assert quiz["total_questions"] == 2
    questions = quiz["questions"]
    assert isinstance(questions, list)
    texts = [q["question"] for q in questions]
    assert texts == ["What is a bond?", "What is equity?"]


def test_generate_batch_prompt_includes_existing_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    class FakeResponse:
        text = "[]"

    class FakeLLM:
        def invoke(self, messages: list[object]) -> FakeResponse:
            captured["prompt"] = str(getattr(messages[1], "content", ""))
            return FakeResponse()

    service = QuizService()
    monkeypatch.setattr(service, "_get_llm", lambda _sel=None: FakeLLM())

    service._generate_batch(1, 1, 2, "material", None, existing=["What is a bond?"])

    assert "What is a bond?" in captured["prompt"]
    assert "Do NOT repeat" in captured["prompt"]


def test_clean_concepts_keeps_only_known_names_case_insensitively() -> None:
    allowed = ["IPO", "Stock exchange", "Stop-loss"]

    cleaned = qs._clean_concepts(["ipo", "Made up", "IPO", "stop-loss"], allowed, None)

    assert cleaned == ["IPO", "Stop-loss"]


def test_clean_concepts_puts_focus_first_and_caps_at_two() -> None:
    allowed = ["IPO", "Stock exchange", "Stop-loss"]

    cleaned = qs._clean_concepts(["IPO", "Stop-loss"], allowed, "Stock exchange")

    assert cleaned == ["Stock exchange", "IPO"]


def test_clean_concepts_tolerates_a_non_list() -> None:
    assert qs._clean_concepts("IPO", ["IPO"], None) == []
    assert qs._clean_concepts(None, ["IPO"], "IPO") == ["IPO"]


def test_generate_batch_lists_concepts_and_validates_the_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    class FakeResponse:
        text = (
            '[{"question": "What is an IPO?", "options": {"A": "x", "B": "y"},'
            ' "correct_answer": "A", "concepts": ["ipo", "Invented"]}]'
        )

    class FakeLLM:
        def invoke(self, messages: list[object]) -> FakeResponse:
            captured["prompt"] = str(getattr(messages[1], "content", ""))
            return FakeResponse()

    service = QuizService()
    monkeypatch.setattr(service, "_get_llm", lambda _sel=None: FakeLLM())

    questions = service._generate_batch(
        1, 1, 1, "material", None, concepts=["IPO", "Stock exchange"]
    )

    assert "- Stock exchange" in captured["prompt"]
    assert '"concepts"' in captured["prompt"]
    assert questions[0]["concepts"] == ["IPO"]


def test_generate_batch_focus_is_demanded_and_enforced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    class FakeResponse:
        text = (
            '[{"question": "Q?", "options": {"A": "x", "B": "y"},'
            ' "correct_answer": "A", "concepts": ["IPO"]}]'
        )

    class FakeLLM:
        def invoke(self, messages: list[object]) -> FakeResponse:
            captured["prompt"] = str(getattr(messages[1], "content", ""))
            return FakeResponse()

    service = QuizService()
    monkeypatch.setattr(service, "_get_llm", lambda _sel=None: FakeLLM())

    questions = service._generate_batch(
        1,
        1,
        1,
        "material",
        None,
        concepts=["IPO", "Stop-loss"],
        focus="Stop-loss",
    )

    assert 'must test the concept "Stop-loss"' in captured["prompt"]
    assert questions[0]["concepts"] == ["Stop-loss", "IPO"]


def test_generate_batch_without_concepts_leaves_questions_untagged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    class FakeResponse:
        text = '[{"question": "Q?", "options": {"A": "x"}, "correct_answer": "A"}]'

    class FakeLLM:
        def invoke(self, messages: list[object]) -> FakeResponse:
            captured["prompt"] = str(getattr(messages[1], "content", ""))
            return FakeResponse()

    service = QuizService()
    monkeypatch.setattr(service, "_get_llm", lambda _sel=None: FakeLLM())

    questions = service._generate_batch(1, 1, 1, "material", None)

    assert "concepts" not in captured["prompt"]
    assert "concepts" not in questions[0]


def test_generated_questions_carry_their_chapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QuizService()
    monkeypatch.setattr(service, "_fetch_chapter_content", lambda _m, _c: "content")
    monkeypatch.setattr(
        service,
        "_generate_batch",
        lambda *_a, **_k: [{"question": "Unique?", "options": {"A": "x"}}],
    )

    questions = service._generate_for_chapter(2, 3, 1)

    assert questions[0]["module_no"] == 2
    assert questions[0]["chapter_no"] == 3


def test_quiz_generation_passes_each_chapters_concepts_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QuizService()
    monkeypatch.setattr(
        service, "_get_user_question_chapters", lambda _c, _u=None: set()
    )
    monkeypatch.setattr(qs, "resolve_selection", lambda _sid: None)
    seen: dict[tuple[int, int], list[str] | None] = {}

    def fake_chapter(  # noqa: PLR0913
        module_no: int,
        chapter_no: int,
        count: int,
        selection: object = None,
        concepts: list[str] | None = None,
        focus: str | None = None,
    ) -> list[dict]:
        seen[(module_no, chapter_no)] = concepts
        return [{"question": f"Q {module_no}.{chapter_no}", "options": {"A": "x"}}]

    monkeypatch.setattr(service, "_generate_for_chapter", fake_chapter)

    class FakeRedis:
        def setex(self, key: str, ttl: int, value: str) -> None:
            return None

    monkeypatch.setattr(QuizService, "_redis", staticmethod(FakeRedis))

    service._generate_quiz_sync(
        1,
        completed_chapters=[(1, 1)],
        concepts_by_chapter={(1, 1): ["IPO"]},
    )

    assert seen == {(1, 1): ["IPO"]}


def test_generate_for_concepts_targets_each_concept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QuizService()
    monkeypatch.setattr(qs, "resolve_selection", lambda _sid: None)
    calls: list[tuple[int, int, int, list[str] | None, str | None]] = []

    def fake_chapter(  # noqa: PLR0913
        module_no: int,
        chapter_no: int,
        count: int,
        selection: object = None,
        concepts: list[str] | None = None,
        focus: str | None = None,
    ) -> list[dict]:
        calls.append((module_no, chapter_no, count, concepts, focus))
        return [{"question": f"About {focus}"}]

    monkeypatch.setattr(service, "_generate_for_chapter", fake_chapter)

    questions = service._generate_for_concepts_sync(
        [(1, 1, "IPO"), (1, 2, "Stop-loss")],
        {(1, 1): ["IPO", "Exchange"], (1, 2): ["Stop-loss"]},
        None,
    )

    assert sorted(calls, key=lambda c: c[1]) == [
        (1, 1, 1, ["IPO", "Exchange"], "IPO"),
        (1, 2, 1, ["Stop-loss"], "Stop-loss"),
    ]
    assert {q["question"] for q in questions} == {"About IPO", "About Stop-loss"}


def test_chunks_about_picks_the_chunks_that_discuss_the_concept() -> None:
    texts = [
        "Opening remarks about the market.",
        "Intro to orders.",
        "A stop-loss order limits the loss. Place the stop-loss below support.",
        "Unrelated glossary of terms.",
        "More on stop loss placement and trailing a stop-loss.",
    ]

    picked = qs._chunks_about(texts, "Stop-loss")

    assert picked == [texts[2], texts[4]]


def test_chunks_about_falls_back_to_opening_chunks() -> None:
    texts = [f"chunk {i}" for i in range(9)]

    picked = qs._chunks_about(texts, "Fibonacci retracement")

    assert picked == texts[:5]


def test_focused_generation_reads_concept_specific_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QuizService()
    asked: list[tuple[int, int, str | None]] = []

    def fetch(module_no: int, chapter_no: int, focus: str | None = None) -> str:
        asked.append((module_no, chapter_no, focus))
        return "material"

    monkeypatch.setattr(service, "_fetch_chapter_content", fetch)
    monkeypatch.setattr(
        service,
        "_generate_batch",
        lambda *_a, **_k: [{"question": "Unique?", "options": {"A": "x"}}],
    )

    service._generate_for_chapter(1, 6, 1, None, concepts=["IPO"], focus="IPO")
    service._generate_for_chapter(1, 6, 1)

    assert asked == [(1, 6, "IPO"), (1, 6, None)]
