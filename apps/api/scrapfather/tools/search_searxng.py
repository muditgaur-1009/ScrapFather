"""SearXNG web search tool. Primary search backend."""

from __future__ import annotations

import json
from typing import Type

import httpx
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.config import get_settings
from scrapfather.tools._common import safe_tool


class SearchWebInput(BaseModel):
    query: str = Field(..., description="The search query string.")
    max_results: int = Field(8, description="Maximum number of results (1-15).")


class SearchWebTool(BaseTool):
    name: str = "search_web"
    description: str = (
        "Search the open web via a self-hosted SearXNG meta-search instance. "
        "Returns a JSON list of {title, url, snippet} results from Google, Bing, "
        "DuckDuckGo, Wikipedia, arXiv, GitHub and more. Use this as the primary "
        "way to discover sources about a topic."
    )
    args_schema: Type[BaseModel] = SearchWebInput

    @safe_tool
    def _run(self, query: str, max_results: int = 8) -> str:
        s = get_settings()
        max_results = max(1, min(15, int(max_results)))
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(
                f"{s.searxng_base_url}/search",
                params={
                    "q": query,
                    "format": "json",
                    "language": "en",
                    "safesearch": 0,
                },
                headers={"User-Agent": "ScrapFather/0.1 (research agent)"},
            )
            resp.raise_for_status()
            data = resp.json()

        results = []
        for r in data.get("results", [])[:max_results]:
            results.append(
                {
                    "title": r.get("title", "")[:200],
                    "url": r.get("url", ""),
                    "snippet": (r.get("content") or "")[:300],
                }
            )
        if not results:
            return "ERROR: no results (SearXNG returned empty). Try a simpler query or use search_ddgs."
        return json.dumps(results, ensure_ascii=False)
