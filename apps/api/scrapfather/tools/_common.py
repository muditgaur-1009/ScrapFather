"""Shared helpers for tools. Keeps error handling consistent so a 3B model
sees a short, recoverable error string instead of a Python exception.
"""

from __future__ import annotations

import json
from functools import wraps
from typing import Any, Callable


def safe_tool(fn: Callable[..., Any]) -> Callable[..., str]:
    """Decorator: swallow exceptions and return a short JSON error string.

    CrewAI tools that raise exceptions can derail small models. We always
    return a string; if something fails, the string begins with `ERROR:` so
    the agent can detect it in plain text.
    """

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            result = fn(*args, **kwargs)
            if isinstance(result, str):
                return result
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: {type(exc).__name__}: {exc}"

    return wrapper


def truncate(text: str, max_chars: int = 4000) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n... [truncated, {len(text) - max_chars} more chars]"
