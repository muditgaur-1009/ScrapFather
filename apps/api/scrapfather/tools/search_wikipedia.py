"""Wikipedia search + short summary via the official REST API."""

from __future__ import annotations

import json
from typing import Type

import httpx
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.tools._common import safe_tool, truncate


class SearchWikipediaInput(BaseModel):
    query: str = Field(..., description="A topic or entity name to look up.")
    max_results: int = Field(3, description="Max matching pages to return (1-5).")


class SearchWikipediaTool(BaseTool):
    name: str = "search_wikipedia"
    description: str = (
        "Search English Wikipedia and return the top pages with a short "
        "extract for each. Use for encyclopedic background and factual "
        "anchors. Returns JSON list of {title, url, extract}."
    )
    args_schema: Type[BaseModel] = SearchWikipediaInput

    @safe_tool
    def _run(self, query: str, max_results: int = 3) -> str:
        max_results = max(1, min(5, int(max_results)))
        with httpx.Client(
            timeout=15.0,
            headers={"User-Agent": "ScrapFather/0.1 (research agent)"},
            follow_redirects=True,
        ) as client:
            search_resp = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": max_results,
                    "format": "json",
                },
            )
            search_resp.raise_for_status()
            hits = search_resp.json().get("query", {}).get("search", [])

            results = []
            for hit in hits:
                title = hit["title"]
                summary_resp = client.get(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}"
                )
                if summary_resp.status_code != 200:
                    continue
                data = summary_resp.json()
                results.append(
                    {
                        "title": title,
                        "url": data.get("content_urls", {})
                        .get("desktop", {})
                        .get("page", f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"),
                        "extract": truncate(data.get("extract", ""), 800),
                    }
                )
        if not results:
            return "ERROR: no Wikipedia matches."
        return json.dumps(results, ensure_ascii=False)
