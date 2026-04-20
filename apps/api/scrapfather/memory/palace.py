"""Cross-job memory palace — inspired by MemPalace, built on our sqlite-vec stack.

The "palace" holds three kinds of memory that persist across research jobs:

  source_quality  — URLs / domains that historically produced good content.
                    Updated when users leave positive RLHF feedback.

  entity_fact     — Key entities, definitions, and relationships extracted from
                    high-quality reports. Gives the Consigliere factual grounding
                    when planning follow-up research on related topics.

  plan_pattern    — Research plan skeletons (sub-questions + query sets) from
                    jobs that were rated 4-5 stars. Reused as a starting point
                    for similar future topics.

Everything is vector-indexed with nomic-embed-text so recall is semantic (not
keyword-exact). The quality score is nudged up/down by RLHF feedback so the
palace self-cleans over time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any
from urllib.parse import urlparse

from scrapfather.db import repo
from scrapfather.llm import get_embedder

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _mem_id(kind: str, *parts: str) -> str:
    """Deterministic memory id so we upsert, not duplicate."""
    key = f"{kind}::" + "::".join(parts)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:24]


def _embed(text: str) -> list[float]:
    return get_embedder().embed(text)


# ---------------------------------------------------------------------------
# write memories
# ---------------------------------------------------------------------------


def remember_good_source(
    *,
    url: str,
    title: str,
    topic_hint: str,
    quality: float,
) -> None:
    """Store a URL that produced good content, keyed by its topic context."""
    domain = urlparse(url).netloc or url
    mem_id = _mem_id("source_quality", url)
    content = {"url": url, "title": title[:200], "domain": domain}
    try:
        embedding = _embed(f"{topic_hint} {title}")
        repo.upsert_memory(
            mem_id,
            kind="source_quality",
            topic_hint=topic_hint[:200],
            content=content,
            quality=quality,
            embedding=embedding,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("remember_good_source failed: %s", exc)


def remember_entity_facts(*, topic: str, facts: list[str]) -> None:
    """Store extracted entity facts from a research report."""
    for fact in facts[:20]:  # cap per job
        fact = fact.strip()
        if len(fact) < 20:
            continue
        mem_id = _mem_id("entity_fact", topic, fact[:80])
        try:
            embedding = _embed(fact)
            repo.upsert_memory(
                mem_id,
                kind="entity_fact",
                topic_hint=topic[:200],
                content={"fact": fact},
                quality=0.5,
                embedding=embedding,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("remember_entity_facts failed: %s", exc)


def remember_plan_pattern(
    *,
    topic: str,
    questions: list[str],
    search_queries: list[str],
    rating: int,
) -> None:
    """Store a research plan skeleton from a high-rated job (4-5 stars)."""
    if rating < 4:
        return
    mem_id = _mem_id("plan_pattern", topic)
    quality = (rating - 1) / 4.0  # 4→0.75, 5→1.0
    try:
        embedding = _embed(topic + " " + " ".join(questions[:3]))
        repo.upsert_memory(
            mem_id,
            kind="plan_pattern",
            topic_hint=topic[:200],
            content={"questions": questions, "search_queries": search_queries},
            quality=quality,
            embedding=embedding,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("remember_plan_pattern failed: %s", exc)


# ---------------------------------------------------------------------------
# recall memories
# ---------------------------------------------------------------------------


def recall_for_planning(topic: str) -> dict[str, Any]:
    """Retrieve relevant memories to inject into the Consigliere's prompt.

    Returns a dict with keys:
      entity_facts    — list of relevant factual strings
      good_sources    — list of {url, title, domain} dicts
      plan_template   — best matching plan skeleton or None
    """
    try:
        q_emb = _embed(topic)
    except Exception as exc:  # noqa: BLE001
        log.warning("recall_for_planning embed failed: %s", exc)
        return {"entity_facts": [], "good_sources": [], "plan_template": None}

    entity_mems = repo.recall_memories(q_emb, kind="entity_fact", k=6, min_quality=0.3)
    source_mems = repo.recall_memories(q_emb, kind="source_quality", k=8, min_quality=0.4)
    plan_mems = repo.recall_memories(q_emb, kind="plan_pattern", k=1, min_quality=0.6)

    entity_facts = [m["content"]["fact"] for m in entity_mems]
    good_sources = [m["content"] for m in source_mems]
    plan_template = plan_mems[0]["content"] if plan_mems else None

    return {
        "entity_facts": entity_facts,
        "good_sources": good_sources,
        "plan_template": plan_template,
    }


def extract_facts_from_report(markdown: str) -> list[str]:
    """Heuristic: pull sentences that look like factual claims from the report.

    Used to auto-populate entity_fact memories after a research run.
    No LLM call — purely regex, fast and free.
    """
    facts: list[str] = []
    # Split on sentence boundaries, keep ones that look declarative.
    sentences = re.split(r"(?<=[.!?])\s+", markdown)
    for s in sentences:
        s = s.strip()
        # Skip headings, citations, URLs, very short/long strings.
        if s.startswith("#") or s.startswith("[") or "http" in s:
            continue
        if len(s) < 40 or len(s) > 400:
            continue
        # Keep sentences that contain a number, year, or strong verb.
        if re.search(r"\b(is|are|was|were|developed|invented|founded|built|uses?|provides?|contains?|\d{4}|\d+%)\b", s, re.I):
            facts.append(s)
        if len(facts) >= 25:
            break
    return facts


# ---------------------------------------------------------------------------
# RLHF integration: called after user rates a job
# ---------------------------------------------------------------------------


def consolidate_after_feedback(job_id: str, rating: int) -> None:
    """After a user rates a job, persist useful learnings into the memory palace.

    Steps:
      1. Boost high-quality sources' memory entries.
      2. If rating >= 4, extract entity facts from the report.
      3. If rating >= 4, store the plan as a pattern.
    """
    from scrapfather.crew.consigliere import ResearchPlan

    try:
        job = repo.get_job(job_id)
        if not job:
            return
        topic = job["topic"]
        signal = (rating - 1) / 4.0

        # Boost / demote source memories
        sources = repo.list_job_sources(job_id)
        for src in sources:
            remember_good_source(
                url=src["url"],
                title=src.get("title") or src["url"],
                topic_hint=topic,
                quality=signal,
            )

        if rating >= 4:
            # Extract facts from the report
            report = repo.get_report(job_id)
            if report and report.get("markdown"):
                facts = extract_facts_from_report(report["markdown"])
                remember_entity_facts(topic=topic, facts=facts)

            # Store plan pattern (we don't persist the plan itself, so re-build
            # a minimal skeleton from the section titles in the report)
            if report and report.get("markdown"):
                headings = re.findall(r"^##\s+(.+)$", report["markdown"], re.MULTILINE)
                questions = [h.strip() for h in headings if h.strip() and h.strip().lower() not in ("conclusion", "references")]
                if questions:
                    remember_plan_pattern(
                        topic=topic,
                        questions=questions,
                        search_queries=[f"{topic} {q}" for q in questions[:4]],
                        rating=rating,
                    )
    except Exception as exc:  # noqa: BLE001
        log.warning("consolidate_after_feedback failed for job %s: %s", job_id, exc)
