"""Crawl4AI-powered URL scraping. Returns clean Markdown."""

from __future__ import annotations

import asyncio
from typing import Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.config import get_settings
from scrapfather.tools._common import safe_tool, truncate


class ScrapeUrlInput(BaseModel):
    url: str = Field(..., description="The full URL to fetch and clean.")


class ScrapeUrlTool(BaseTool):
    name: str = "scrape_url"
    description: str = (
        "Fetch a URL with a headless browser (Crawl4AI + Playwright) and "
        "return the page as clean Markdown. Use this on promising URLs from "
        "search results to get their actual content for analysis. One URL at "
        "a time. If it fails, try extract_article on the same URL."
    )
    args_schema: Type[BaseModel] = ScrapeUrlInput

    @safe_tool
    def _run(self, url: str) -> str:
        s = get_settings()

        async def _inner() -> str:
            # Imported lazily; Crawl4AI pulls in Playwright which is heavy.
            from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig

            browser_cfg = BrowserConfig(headless=True, verbose=False)
            run_cfg = CrawlerRunConfig(
                page_timeout=s.scrape_timeout_sec * 1000,
                word_count_threshold=20,
            )
            async with AsyncWebCrawler(config=browser_cfg) as crawler:
                result = await crawler.arun(url=url, config=run_cfg)
                if not result.success:
                    return f"ERROR: crawl4ai failed: {result.error_message or 'unknown'}"
                markdown = (
                    getattr(result, "markdown", None)
                    or getattr(result, "fit_markdown", None)
                    or ""
                )
                if not markdown:
                    return "ERROR: crawl4ai returned empty markdown."
                title = (result.metadata or {}).get("title", "")
                header = f"# {title}\n\n<{url}>\n\n" if title else f"<{url}>\n\n"
                return header + truncate(str(markdown), 12000)

        # If we're already inside a running event loop, offload to a new thread
        # so asyncio.run() can create and own a fresh loop safely.
        in_running_loop = False
        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False

        if not in_running_loop:
            return asyncio.run(_inner())

        import concurrent.futures

        def _runner() -> str:
            return asyncio.run(_inner())

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            return ex.submit(_runner).result()
