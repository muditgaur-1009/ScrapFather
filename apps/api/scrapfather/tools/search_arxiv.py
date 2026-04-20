"""arXiv search via the `arxiv` PyPI package."""

from __future__ import annotations

import json
from typing import Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.tools._common import safe_tool, truncate


class SearchArxivInput(BaseModel):
    query: str = Field(..., description="Search query for academic papers.")
    max_results: int = Field(5, description="Max papers to return (1-10).")


class SearchArxivTool(BaseTool):
    name: str = "search_arxiv"
    description: str = (
        "Search arXiv for academic papers. Use for technical or scientific "
        "topics where peer-reviewed sources matter. Returns JSON list of "
        "{title, url, authors, published, summary}."
    )
    args_schema: Type[BaseModel] = SearchArxivInput

    @safe_tool
    def _run(self, query: str, max_results: int = 5) -> str:
        import arxiv

        max_results = max(1, min(10, int(max_results)))
        client = arxiv.Client(page_size=max_results, delay_seconds=3.0, num_retries=2)
        search = arxiv.Search(
            query=query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.Relevance,
        )
        results = []
        for r in client.results(search):
            results.append(
                {
                    "title": r.title,
                    "url": r.entry_id,
                    "authors": [a.name for a in r.authors][:5],
                    "published": r.published.isoformat() if r.published else None,
                    "summary": truncate(r.summary or "", 600),
                }
            )
        if not results:
            return "ERROR: no arXiv matches."
        return json.dumps(results, ensure_ascii=False)
