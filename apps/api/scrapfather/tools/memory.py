"""Memory tools: save scraped content to DB and recall chunks via vector search."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from contextvars import ContextVar
from typing import Type
from urllib.parse import urlparse

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from scrapfather.config import get_settings
from scrapfather.db import repo
from scrapfather.llm import get_embedder
from scrapfather.tools._common import safe_tool

# Job id for the current crew run is kept as a module-level so tools bound to
# the crew can access it without CrewAI having to pass state through prompts.
# The runner sets it via set_current_job_id() before running the crew.
_CURRENT_JOB_ID: ContextVar[str | None] = ContextVar("current_job_id", default=None)


def set_current_job_id(job_id: str | None) -> None:
    _CURRENT_JOB_ID.set(job_id)


def get_current_job_id() -> str | None:
    return _CURRENT_JOB_ID.get()


def _require_job_id() -> str:
    job_id = get_current_job_id()
    if not job_id:
        raise RuntimeError("No active job id; call set_current_job_id() first.")
    return job_id


# ---------------------------------------------------------------------------
# chunking
# ---------------------------------------------------------------------------


def _chunk_text(text: str, *, target_chars: int = 1200, overlap: int = 150) -> list[str]:
    """Very simple paragraph-aware chunker."""
    text = text.strip()
    if not text:
        return []
    paras = re.split(r"\n\s*\n", text)
    chunks: list[str] = []
    buf = ""
    for p in paras:
        p = p.strip()
        if not p:
            continue
        if len(buf) + len(p) + 2 <= target_chars:
            buf = f"{buf}\n\n{p}" if buf else p
        else:
            if buf:
                chunks.append(buf)
            if len(p) <= target_chars:
                buf = p
            else:
                # hard split an oversized paragraph
                for i in range(0, len(p), target_chars - overlap):
                    chunks.append(p[i : i + target_chars])
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


# ---------------------------------------------------------------------------
# save
# ---------------------------------------------------------------------------


class SaveSourceInput(BaseModel):
    url: str = Field(..., description="Canonical URL of the source.")
    title: str = Field("", description="Page title (can be empty).")
    content: str = Field(..., description="Cleaned Markdown content of the source.")
    tool: str = Field(
        "manual",
        description="Name of the tool that produced this content (e.g. scrape_url, extract_article).",
    )


class SaveSourceTool(BaseTool):
    name: str = "save_source"
    description: str = (
        "Persist a scraped source (cleaned markdown) to the local research "
        "database. Must be called for every useful page so the Ghostwriter "
        "can retrieve it later. Returns the source_id on success."
    )
    args_schema: Type[BaseModel] = SaveSourceInput

    @safe_tool
    def _run(self, url: str, title: str = "", content: str = "", tool: str = "manual") -> str:
        job_id = _require_job_id()
        settings = get_settings()

        if not content or not content.strip():
            return "ERROR: empty content, nothing saved."

        # Write raw markdown to disk keyed by url hash.
        url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
        rel_path = f"{job_id}_{url_hash}.md"
        full_path = settings.raw_dir / rel_path
        full_path.write_text(content, encoding="utf-8")

        domain = urlparse(url).netloc or None
        word_count = len(content.split())

        source_id = repo.insert_source(
            job_id=job_id,
            url=url,
            title=title[:200] if title else None,
            domain=domain,
            raw_path=rel_path,
            word_count=word_count,
            tool=tool,
        )

        # Chunk + embed + store.
        chunks = _chunk_text(content)
        if chunks:
            embedder = get_embedder()
            embedded = [(c, embedder.embed(c)) for c in chunks]
            repo.insert_chunks(source_id, embedded)

        return json.dumps(
            {"source_id": source_id, "chunks": len(chunks), "words": word_count}
        )


# ---------------------------------------------------------------------------
# recall
# ---------------------------------------------------------------------------


class RecallSourcesInput(BaseModel):
    query: str = Field(..., description="Natural-language query to search over saved sources.")
    k: int = Field(6, description="Number of chunks to return (1-12).")


class RecallSourcesTool(BaseTool):
    name: str = "recall_sources"
    description: str = (
        "Semantic search over all sources saved in this research job. "
        "Returns the top-k matching text chunks with their source URL and "
        "title. Use this while writing the report to ground each paragraph."
    )
    args_schema: Type[BaseModel] = RecallSourcesInput

    @safe_tool
    def _run(self, query: str, k: int = 6) -> str:
        job_id = _require_job_id()
        k = max(1, min(12, int(k)))
        embedder = get_embedder()
        q_emb = embedder.embed(query)
        rows = repo.recall_chunks(job_id, q_emb, k=k)
        out = [
            {
                "source_id": r["source_id"],
                "url": r["url"],
                "title": r["title"],
                "text": r["text"],
            }
            for r in rows
        ]
        return json.dumps(out, ensure_ascii=False)
