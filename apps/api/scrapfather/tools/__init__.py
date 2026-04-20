"""Agent tools. Each file defines one CrewAI BaseTool subclass."""

from scrapfather.tools.extract_trafilatura import ExtractArticleTool
from scrapfather.tools.memory import RecallSourcesTool, SaveSourceTool
from scrapfather.tools.scrape_crawl4ai import ScrapeUrlTool
from scrapfather.tools.search_arxiv import SearchArxivTool
from scrapfather.tools.search_ddgs import SearchDdgsTool
from scrapfather.tools.search_github import SearchGithubTool
from scrapfather.tools.search_searxng import SearchWebTool
from scrapfather.tools.search_wikipedia import SearchWikipediaTool

__all__ = [
    "SearchWebTool",
    "SearchDdgsTool",
    "SearchWikipediaTool",
    "SearchArxivTool",
    "SearchGithubTool",
    "ScrapeUrlTool",
    "ExtractArticleTool",
    "SaveSourceTool",
    "RecallSourcesTool",
]
