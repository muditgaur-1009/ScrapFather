"""DuckDuckGo search via the ddgs Python package. No API key required."""

from __future__ import annotations

import json
from typing import Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.tools._common import safe_tool


class SearchDdgsInput(BaseModel):
    query: str = Field(..., description="The search query string.")
    max_results: int = Field(8, description="Maximum number of results (1-15).")


class SearchDdgsTool(BaseTool):
    name: str = "search_ddgs"
    description: str = (
        "Fallback web search using DuckDuckGo (no API key). Use this if "
        "search_web (SearXNG) fails or returns nothing. Returns JSON list of "
        "{title, url, snippet}."
    )
    args_schema: Type[BaseModel] = SearchDdgsInput

    @safe_tool
    def _run(self, query: str, max_results: int = 8) -> str:
        # Imported lazily so the package is optional at import time.
        from ddgs import DDGS

        max_results = max(1, min(15, int(max_results)))
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append(
                    {
                        "title": (r.get("title") or "")[:200],
                        "url": r.get("href") or r.get("url") or "",
                        "snippet": (r.get("body") or "")[:300],
                    }
                )
        if not results:
            return "ERROR: no results from DuckDuckGo."
        return json.dumps(results, ensure_ascii=False)
