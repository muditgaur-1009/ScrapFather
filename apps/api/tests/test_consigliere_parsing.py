"""Tests the Consigliere JSON parsing without calling the LLM."""

from __future__ import annotations

import pytest

from scrapfather.crew.consigliere import _extract_json, _fallback_plan


def test_extract_json_plain() -> None:
    data = _extract_json('{"questions": ["a"], "search_queries": ["b"]}')
    assert data["questions"] == ["a"]


def test_extract_json_with_code_fence() -> None:
    blob = '```json\n{"questions": ["a"], "search_queries": ["b"]}\n```'
    data = _extract_json(blob)
    assert data["search_queries"] == ["b"]


def test_extract_json_embedded_in_prose() -> None:
    blob = 'Here you go:\n{"questions": ["a", "b"], "search_queries": ["c"]}\nhope this helps'
    data = _extract_json(blob)
    assert len(data["questions"]) == 2


def test_extract_json_invalid_raises() -> None:
    with pytest.raises(Exception):
        _extract_json("no json here at all")


def test_fallback_plan_non_empty() -> None:
    plan = _fallback_plan("the history of pizza")
    assert plan.topic == "the history of pizza"
    assert len(plan.questions) >= 3
    assert len(plan.search_queries) >= 3
