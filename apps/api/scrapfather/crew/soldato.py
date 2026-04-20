"""Il Soldato - the scraper.

Scraping tier order (per URL):
  1. Scrapling fast-HTTP   — TLS-spoofed, no browser, fastest
  2. Crawl4AI              — headless Playwright, best for JS-heavy pages
  3. Trafilatura            — lightweight httpx + article extraction, fallback

Source ranking heuristics (higher score → saved first, within budget):
  - Previously high-quality domain (from memory palace): +0.3
  - High word count: +0.1 per 500 words up to 0.3
  - Wikipedia / arXiv / GitHub: +0.2 base credibility bonus
  - Bot-detection pages detected after fetch: −1.0 (discard)

Reflection pass: when `gap_queries` is provided, the Soldato runs a second
focused pass on those queries only, within the remaining URL budget.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

from scrapfather.config import get_settings
from scrapfather.crew.consigliere import ResearchPlan
from scrapfather.db import repo
from scrapfather.tools.extract_trafilatura import ExtractArticleTool
from scrapfather.tools.memory import SaveSourceTool
from scrapfather.tools.scrape_crawl4ai import ScrapeUrlTool
from scrapfather.tools.scrape_scrapling import ScrapeScraplingTool
from scrapfather.tools.search_ddgs import SearchDdgsTool
from scrapfather.tools.search_searxng import SearchWebTool
from scrapfather.tools.search_wikipedia import SearchWikipediaTool

log = logging.getLogger(__name__)

Emit = Callable[[str, str, dict[str, Any]], None]


@dataclass
class ScrapedSource:
    url: str
    title: str
    source_id: str
    word_count: int


# ---------------------------------------------------------------------------
# domain lists
# ---------------------------------------------------------------------------

_BLOCKED_DOMAINS = {
    "twitter.com", "x.com", "facebook.com", "instagram.com",
    "linkedin.com", "pinterest.com", "youtube.com", "youtu.be",
}

_CREDIBLE_DOMAINS = {
    "wikipedia.org", "arxiv.org", "github.com", "scholar.google.com",
    "pubmed.ncbi.nlm.nih.gov", "nature.com", "science.org",
    "bbc.com", "reuters.com", "apnews.com",
}

_BOT_SIGNALS = [
    "cloudflare", "checking your browser", "captcha",
    "access denied", "please enable javascript",
]


def _is_scrapeable(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    host = (urlparse(url).netloc or "").lower()
    return not any(host == d or host.endswith("." + d) for d in _BLOCKED_DOMAINS)


def _looks_gated(text: str) -> bool:
    lc = text.lower()[:1500]
    return any(s in lc for s in _BOT_SIGNALS) or len(text.strip()) < 150


def _domain_quality(url: str, memory_ctx: dict) -> float:
    """Base quality score for a URL before we even fetch it."""
    host = (urlparse(url).netloc or "").lower().lstrip("www.")
    score = 0.0
    # Credibility bonus
    if any(host == d or host.endswith("." + d) for d in _CREDIBLE_DOMAINS):
        score += 0.2
    # Memory palace: has this domain been good before?
    good = memory_ctx.get("good_sources") or []
    if any(s.get("domain", "").lstrip("www.") == host for s in good):
        score += 0.3
    return score


def _parse_results(raw: str) -> list[dict[str, Any]]:
    if not raw or raw.startswith("ERROR"):
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


# ---------------------------------------------------------------------------
# three-tier fetch
# ---------------------------------------------------------------------------


def _fetch_url(
    url: str,
    scrapling: ScrapeScraplingTool,
    crawl4ai: ScrapeUrlTool,
    trafilatura: ExtractArticleTool,
    emit: Emit,
) -> tuple[str, str]:  # (content, tool_name) or ("ERROR:...", "none")
    """Try Scrapling → Crawl4AI → Trafilatura. Return first that works."""
    # Tier 1: Scrapling fast HTTP
    emit("tool_call", "soldato", {"tool": "scrape_scrapling", "url": url})
    content = scrapling._run(url=url, force_browser=False)
    if content and not content.startswith("ERROR") and not _looks_gated(content):
        return content, "scrapling.Fetcher"

    # Tier 2: Crawl4AI (handles JS-heavy pages well)
    emit("tool_call", "soldato", {"tool": "scrape_crawl4ai", "url": url})
    content = crawl4ai._run(url=url)
    if content and not content.startswith("ERROR") and not _looks_gated(content):
        return content, "crawl4ai"

    # Tier 3: Trafilatura (simple httpx + article extraction)
    emit("tool_call", "soldato", {"tool": "extract_article", "url": url})
    content = trafilatura._run(url=url)
    if content and not content.startswith("ERROR") and len(content.strip()) > 150:
        return content, "trafilatura"

    return f"ERROR: all three tiers failed for {url}", "none"


# ---------------------------------------------------------------------------
# main loop
# ---------------------------------------------------------------------------


def run_soldato(
    *,
    plan: ResearchPlan,
    emit: Emit,
    gap_queries: list[str] | None = None,
) -> list[ScrapedSource]:
    settings = get_settings()
    search_web = SearchWebTool()
    search_ddgs = SearchDdgsTool()
    search_wiki = SearchWikipediaTool()
    scrapling = ScrapeScraplingTool()
    crawl4ai = ScrapeUrlTool()
    trafilatura = ExtractArticleTool()
    save = SaveSourceTool()

    scraped: list[ScrapedSource] = []
    seen_urls: set[str] = set()
    memory_ctx = plan.memory_context

    # --- Seed URL first (when user pasted a URL) ---
    if plan.seed_url and _is_scrapeable(plan.seed_url):
        emit("status", "soldato", {"msg": f"Analysing seed URL: {plan.seed_url}"})
        content, tool_used = _fetch_url(
            plan.seed_url, scrapling, crawl4ai, trafilatura, emit
        )
        if not content.startswith("ERROR"):
            result = _save(
                save, url=plan.seed_url, title="[Seed URL]",
                content=content, tool=tool_used, emit=emit,
            )
            if result:
                scraped.append(result)
                seen_urls.add(plan.seed_url)

    # --- Wikipedia pass for topic context (skip for URL-mode jobs) ---
    if not plan.seed_url:
        emit("status", "soldato", {"msg": f"Consulting Wikipedia on '{plan.topic}'"})
        wiki_raw = search_wiki._run(query=plan.topic, max_results=2)
        wiki_results = _parse_results(wiki_raw)
        wiki_candidates = [(r["url"], r.get("title", "")) for r in wiki_results if r.get("url")]
    else:
        wiki_candidates = []

    # --- Memory palace: known good sources first ---
    good_urls = [(s["url"], s.get("title", "")) for s in (memory_ctx.get("good_sources") or [])]

    # --- Search loop ---
    queries = (gap_queries or []) + plan.search_queries
    queries = queries[: settings.max_search_queries]

    for query in queries:
        if len(scraped) >= settings.max_sources_per_job:
            break
        emit("tool_call", "soldato", {"tool": "search_web", "query": query})
        results = _parse_results(search_web._run(query=query, max_results=6))
        if not results and settings.enable_ddgs_fallback:
            emit("tool_call", "soldato", {"tool": "search_ddgs", "query": query})
            results = _parse_results(search_ddgs._run(query=query, max_results=6))
        if not results:
            emit("status", "soldato", {"msg": f"No results for '{query}'"})
            continue
        emit("tool_result", "soldato", {"tool": "search", "query": query, "count": len(results)})

        # Rank candidates: credibility + memory quality first
        candidates: list[tuple[float, str, str]] = []
        for r in (wiki_candidates if not query else []) + [(r["url"], r.get("title", "")) for r in results] + good_urls:
            url, title = r if isinstance(r, tuple) else (r.get("url", ""), r.get("title", ""))
            if not url or url in seen_urls or not _is_scrapeable(url):
                continue
            score = _domain_quality(url, memory_ctx)
            candidates.append((score, url, title))
        candidates.sort(key=lambda x: x[0], reverse=True)
        wiki_candidates = []  # consumed

        scraped_this_query = 0
        for _, url, title in candidates:
            if scraped_this_query >= settings.max_scrapes_per_query:
                break
            if len(scraped) >= settings.max_sources_per_job:
                break
            if url in seen_urls:
                continue
            seen_urls.add(url)

            content, tool_used = _fetch_url(url, scrapling, crawl4ai, trafilatura, emit)
            if content.startswith("ERROR"):
                emit("status", "soldato", {"msg": f"Skipped {url}: {content[:80]}"})
                continue

            result = _save(save, url=url, title=title, content=content, tool=tool_used, emit=emit)
            if result:
                scraped.append(result)
                scraped_this_query += 1

    emit("status", "soldato", {"msg": f"Gathered {len(scraped)} sources"})
    return scraped


def _save(
    save: SaveSourceTool,
    *,
    url: str,
    title: str,
    content: str,
    tool: str,
    emit: Emit,
) -> ScrapedSource | None:
    raw = save._run(url=url, title=title or "", content=content, tool=tool)
    if raw.startswith("ERROR"):
        emit("status", "soldato", {"msg": f"save_source failed for {url}: {raw[:80]}"})
        return None
    try:
        saved = json.loads(raw)
    except json.JSONDecodeError:
        return None
    emit(
        "tool_result", "soldato",
        {"tool": tool, "url": url, "words": saved.get("words", 0), "source_id": saved["source_id"]},
    )
    return ScrapedSource(
        url=url,
        title=title or url,
        source_id=saved["source_id"],
        word_count=saved.get("words", 0),
    )
