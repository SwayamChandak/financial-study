"""Tests for concept-list validation, slugs, and the shipped concept file."""

from __future__ import annotations

import json

import pytest

from mastery.seed import DEFAULT_PATH, parse_entries, slugify


def test_slug_is_stable_and_scoped_to_the_module() -> None:
    assert slugify(1, "P/E ratio") == "m1-p-e-ratio"
    assert slugify(2, "P/E ratio") != slugify(1, "P/E ratio")


def test_parse_entries_keeps_sorted_unique_chapters() -> None:
    raw = [
        {
            "module": 2,
            "name": "Momentum",
            "description": "marubozu",
            "chapters": [5, 5, 4],
        },
        {"module": 1, "name": "IPO", "chapters": [1]},
    ]

    entries = parse_entries(raw)

    assert [(e.module_no, e.name) for e in entries] == [(2, "Momentum"), (1, "IPO")]
    assert entries[0].chapters == ((2, 4), (2, 5))
    assert entries[0].description == "marubozu"
    assert entries[1].description == ""


@pytest.mark.parametrize(
    "raw",
    [
        {"module": 1},
        [{"module": "1", "name": "IPO", "chapters": [1]}],
        [{"module": 1, "name": " ", "chapters": [1]}],
        [{"module": 1, "name": "IPO", "chapters": []}],
        [{"module": 1, "name": "IPO", "chapters": "1"}],
        [{"module": 1, "name": "IPO", "chapters": [0]}],
        [
            {"module": 1, "name": "IPO", "chapters": [1]},
            {"module": 1, "name": "ipo", "chapters": [2]},
        ],
        ["not a concept"],
    ],
)
def test_parse_entries_rejects_bad_shapes(raw: object) -> None:
    with pytest.raises(ValueError, match=r"."):
        parse_entries(raw)


def test_shipped_concept_list_matches_the_reviewed_plan() -> None:
    entries = parse_entries(json.loads(DEFAULT_PATH.read_text(encoding="utf-8")))

    by_module: dict[int, int] = {}
    for entry in entries:
        by_module[entry.module_no] = by_module.get(entry.module_no, 0) + 1
    chapters = {chapter for entry in entries for chapter in entry.chapters}

    assert by_module == {1: 10, 2: 27}
    assert len(entries) == 37
    assert {ch for module_no, ch in chapters if module_no == 1} == set(range(1, 13))
    assert {ch for module_no, ch in chapters if module_no == 2} == set(range(1, 21))
