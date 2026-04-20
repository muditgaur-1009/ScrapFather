"""Offline tool tests. No network, no LLM, no Ollama required."""

from __future__ import annotations

import pytest

from scrapfather.tools._common import safe_tool, truncate


def test_truncate_preserves_short() -> None:
    assert truncate("hello") == "hello"


def test_truncate_cuts_long() -> None:
    s = "x" * 100
    out = truncate(s, max_chars=20)
    assert out.startswith("x" * 20)
    assert "truncated" in out


def test_safe_tool_swallows_exceptions() -> None:
    @safe_tool
    def boom() -> str:
        raise ValueError("kaboom")

    result = boom()
    assert isinstance(result, str)
    assert result.startswith("ERROR: ValueError")


def test_safe_tool_json_dumps_non_strings() -> None:
    @safe_tool
    def structured() -> dict:
        return {"a": 1, "b": [1, 2]}

    result = structured()
    assert "a" in result and "1" in result


def test_chunk_text_paragraph_split() -> None:
    from scrapfather.tools.memory import _chunk_text

    text = "first paragraph about coffee.\n\nsecond paragraph about espresso.\n\nthird one."
    chunks = _chunk_text(text, target_chars=60)
    assert len(chunks) >= 2
    assert all(isinstance(c, str) and c.strip() for c in chunks)


def test_chunk_text_hard_split_large_paragraph() -> None:
    from scrapfather.tools.memory import _chunk_text

    text = "word " * 1000
    chunks = _chunk_text(text, target_chars=400)
    assert len(chunks) >= 2
