"""Trafilatura fallback extractor. Simple httpx fetch + clean-text extraction."""

from __future__ import annotations

from typing import Type

import httpx
import trafilatura
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.config import get_settings
from scrapfather.tools._common import safe_tool, truncate


class ExtractArticleInput(BaseModel):
    url: str = Field(..., description="The URL of an article to extract cleanly.")


class ExtractArticleTool(BaseTool):
    name: str = "extract_article"
    description: str = (
        "Fetch a URL with httpx and clean it with Trafilatura. Lightweight "
        "alternative to scrape_url that does not need a browser. Best for "
        "plain articles, blog posts, and news. Returns Markdown-ish text."
    )
    args_schema: Type[BaseModel] = ExtractArticleInput

    @safe_tool
    def _run(self, url: str) -> str:
        s = get_settings()
        with httpx.Client(
            timeout=s.scrape_timeout_sec,
            headers={"User-Agent": "ScrapFather/0.1 (research agent)"},
            follow_redirects=True,
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            html = resp.text

        extracted = trafilatura.extract(
            html,
            output_format="markdown",
            include_links=False,
            include_tables=True,
            favor_precision=True,
        )
        if not extracted:
            return "ERROR: Trafilatura could not extract content."
        return f"<{url}>\n\n" + truncate(extracted, 12000)
