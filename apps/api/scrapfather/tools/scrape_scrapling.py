"""Scrapling-based scraping tool.

Scrapling (https://github.com/D4Vinci/Scrapling) provides three tiers:
  1. Fetcher          — fast TLS-spoofed HTTP requests (no browser)
  2. StealthyFetcher  — Playwright with anti-detection hardening
  3. DynamicFetcher   — full browser for JS-heavy SPAs

We use tier 1 first (fastest, lowest footprint).  If the page returns
suspicious content (Cloudflare gate, empty body), we fall back to
tier 2 StealthyFetcher.

All three tiers share the same CSS/XPath selection API, so the extraction
logic is identical.  Output is returned as plain text / markdown-ish string
that the agent can pass to save_source.

NOTE: `scrapling` must be installed with `pip install "scrapling[fetchers]"`
and `scrapling install` run once to pull browser binaries.  If scrapling is
not installed the tool returns an ERROR string (the agent will then fall back
to Crawl4AI / Trafilatura, which are always available).
"""

from __future__ import annotations

from typing import Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.config import get_settings
from scrapfather.tools._common import safe_tool, truncate

# Signatures that suggest a bot-detection wall, not real content.
_BOT_SIGNALS = [
    "cloudflare",
    "checking your browser",
    "captcha",
    "access denied",
    "please enable javascript",
    "cf-browser-verification",
]


def _looks_gated(text: str) -> bool:
    lc = text.lower()[:2000]
    return any(sig in lc for sig in _BOT_SIGNALS) or len(text.strip()) < 200


def _page_to_text(page: object) -> str:
    """Extract clean text from a Scrapling Page object."""
    # Try to pull the main content block; fall back to full body text.
    try:
        # Common article containers
        for sel in ["article", "main", ".content", "#content", ".post-content", "body"]:
            node = page.css_first(sel)  # type: ignore[attr-defined]
            if node and len(node.text) > 300:
                return node.text
    except Exception:  # noqa: BLE001
        pass
    try:
        return page.get_all_text(ignore_tags=("script", "style", "nav", "footer", "header"))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    try:
        return page.text  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return ""


class ScrapeScraplingInput(BaseModel):
    url: str = Field(..., description="The full URL to fetch with Scrapling.")
    force_browser: bool = Field(
        False,
        description="Set True to skip the fast-HTTP tier and go straight to the stealth browser.",
    )


class ScrapeScraplingTool(BaseTool):
    name: str = "scrape_scrapling"
    description: str = (
        "Fetch a URL using Scrapling's TLS-spoofed HTTP client (fast, no browser). "
        "Automatically upgrades to a stealth browser if the page is gated (Cloudflare, "
        "CAPTCHA, JS-heavy). Returns clean page text. Use this for sites that block "
        "Crawl4AI or return bot-detection pages."
    )
    args_schema: Type[BaseModel] = ScrapeScraplingInput

    @safe_tool
    def _run(self, url: str, force_browser: bool = False) -> str:
        settings = get_settings()

        try:
            from scrapling.fetchers import Fetcher, StealthyFetcher
        except ImportError:
            return (
                "ERROR: scrapling not installed. Run: "
                "pip install 'scrapling[fetchers]' && scrapling install"
            )

        text: str = ""
        used_tier: str = ""

        # --- Tier 1: fast TLS-spoofed HTTP ---
        if not force_browser:
            try:
                page = Fetcher.get(
                    url,
                    timeout=settings.scrape_timeout_sec,
                    stealthy_headers=True,
                )
                text = _page_to_text(page)
                used_tier = "scrapling.Fetcher"
            except Exception:  # noqa: BLE001
                pass

        # --- Tier 2: stealth browser if gated or empty ---
        if not text or _looks_gated(text) or force_browser:
            try:
                page = StealthyFetcher.fetch(
                    url,
                    headless=True,
                    network_idle=True,
                    timeout=settings.scrape_timeout_sec * 1000,
                )
                text = _page_to_text(page)
                used_tier = "scrapling.StealthyFetcher"
            except Exception as exc:  # noqa: BLE001
                if not text:
                    return f"ERROR: Scrapling StealthyFetcher failed: {exc}"

        if not text or len(text.strip()) < 100:
            return "ERROR: Scrapling returned no usable content."

        header = f"<{url}> [{used_tier}]\n\n"
        return header + truncate(text, 12000)
