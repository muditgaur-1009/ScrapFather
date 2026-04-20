"""GitHub repo search via the public REST API (unauthenticated, rate-limited)."""

from __future__ import annotations

import json
from typing import Type

import httpx
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.tools._common import safe_tool


class SearchGithubInput(BaseModel):
    query: str = Field(..., description="Search query for GitHub repositories.")
    max_results: int = Field(5, description="Max repos to return (1-10).")


class SearchGithubTool(BaseTool):
    name: str = "search_github"
    description: str = (
        "Search public GitHub repositories for code/projects related to the "
        "topic. Use when the topic is technical or open-source focused. "
        "Returns JSON list of {full_name, url, description, stars, language}."
    )
    args_schema: Type[BaseModel] = SearchGithubInput

    @safe_tool
    def _run(self, query: str, max_results: int = 5) -> str:
        max_results = max(1, min(10, int(max_results)))
        with httpx.Client(
            timeout=15.0,
            headers={
                "User-Agent": "ScrapFather/0.1",
                "Accept": "application/vnd.github+json",
            },
        ) as client:
            resp = client.get(
                "https://api.github.com/search/repositories",
                params={"q": query, "per_page": max_results, "sort": "stars"},
            )
            resp.raise_for_status()
            items = resp.json().get("items", [])

        results = [
            {
                "full_name": it["full_name"],
                "url": it["html_url"],
                "description": (it.get("description") or "")[:300],
                "stars": it.get("stargazers_count", 0),
                "language": it.get("language"),
            }
            for it in items
        ]
        if not results:
            return "ERROR: no GitHub matches."
        return json.dumps(results, ensure_ascii=False)
