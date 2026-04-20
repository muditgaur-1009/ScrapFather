"""Top-level crew orchestration.

Deep-research loop (with reflection):
  1. Consigliere  → build plan (memory-injected, URL-aware)
  2. Soldato      → scrape sources (3-tier: Scrapling → Crawl4AI → Trafilatura)
  3. Consigliere  → detect gaps in what was found  (REFLECTION)
  4. Soldato      → targeted second pass on gap queries (if gaps exist)
  5. Ghostwriter  → synthesize + write cited report
  6. Memory       → auto-extract entity facts for future jobs
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from scrapfather.crew.consigliere import ResearchPlan, build_plan, detect_gaps
from scrapfather.crew.detect import detect_input
from scrapfather.crew.ghostwriter import write_report
from scrapfather.crew.soldato import run_soldato
from scrapfather.db import repo
from scrapfather.memory.palace import consolidate_after_feedback, extract_facts_from_report, remember_entity_facts
from scrapfather.tools.memory import set_current_job_id

log = logging.getLogger(__name__)

Emit = Callable[[str, str, dict], None]


@dataclass
class CrewResult:
    job_id: str
    markdown: str
    source_count: int


def run_crew(*, job_id: str, topic: str, emit: Emit) -> CrewResult:
    set_current_job_id(job_id)
    try:
        detected = detect_input(topic)
        _log_input_type(detected.input_type, topic, emit)

        # ── 1. Consigliere: plan ──────────────────────────────────────────
        repo.set_job_status(job_id, "planning")
        emit("status", "consigliere", {"msg": f"Planning research on '{topic}'"})
        plan = build_plan(detected)
        emit("thought", "consigliere", {
            "input_type": detected.input_type,
            "seed_url": detected.seed_url,
            "questions": plan.questions,
            "search_queries": plan.search_queries,
            "memory_hits": {
                "entity_facts": len(plan.memory_context.get("entity_facts") or []),
                "good_sources": len(plan.memory_context.get("good_sources") or []),
                "plan_template": bool(plan.memory_context.get("plan_template")),
            },
        })

        # ── 2. Soldato: first scraping pass ───────────────────────────────
        repo.set_job_status(job_id, "scraping")
        emit("status", "soldato", {"msg": "Hitting the streets"})
        sources = run_soldato(plan=plan, emit=emit)

        # ── 3. Consigliere: reflection (gap detection) ────────────────────
        gap_queries: list[str] = []
        if sources and plan.questions:
            emit("status", "consigliere", {"msg": "Reviewing what was found..."})
            source_titles = [s.title for s in sources]
            gaps = detect_gaps(plan=plan, source_titles=source_titles)
            if gaps:
                emit("thought", "consigliere", {"gaps_detected": gaps})
                # Build targeted search queries from the gap questions
                gap_queries = [f"{plan.topic} {g}" for g in gaps]

        # ── 4. Soldato: gap-filling second pass (if needed) ───────────────
        if gap_queries and len(sources) < repo.get_settings_max_sources():
            emit("status", "soldato", {
                "msg": f"Running second pass on {len(gap_queries)} gap(s)"
            })
            extra = run_soldato(plan=plan, emit=emit, gap_queries=gap_queries)
            # Deduplicate by source_id
            existing_ids = {s.source_id for s in sources}
            sources += [s for s in extra if s.source_id not in existing_ids]
            emit("status", "soldato", {
                "msg": f"Total sources after reflection pass: {len(sources)}"
            })

        if not sources:
            emit("status", "soldato", {"msg": "Came back empty-handed"})

        # ── 5. Ghostwriter: synthesize ────────────────────────────────────
        repo.set_job_status(job_id, "writing")
        emit("status", "ghostwriter", {"msg": "Writing the dossier"})
        report = write_report(job_id=job_id, plan=plan, sources=sources, emit=emit)

        repo.save_report(
            job_id,
            report.markdown,
            [{"n": c.n, "source_id": c.source_id, "url": c.url, "title": c.title}
             for c in report.citations],
        )

        # ── 6. Auto-extract entity facts into memory palace ───────────────
        _auto_consolidate(job_id=job_id, topic=topic, markdown=report.markdown)

        repo.set_job_status(job_id, "done")
        emit("status", "system", {"msg": "Report delivered. Awaiting your verdict."})
        return CrewResult(
            job_id=job_id, markdown=report.markdown, source_count=len(sources)
        )

    except Exception as exc:  # noqa: BLE001
        log.exception("Crew failed on job %s", job_id)
        repo.set_job_status(job_id, "failed", error=str(exc))
        emit("status", "system", {"msg": f"The operation failed: {exc}"})
        raise
    finally:
        set_current_job_id(None)


def _log_input_type(input_type: str, topic: str, emit: Emit) -> None:
    if input_type == "url":
        emit("status", "system", {
            "msg": f"URL detected — will scrape {topic} directly as the primary source"
        })
    else:
        emit("status", "system", {"msg": f"Research topic: \"{topic}\""})


def _auto_consolidate(*, job_id: str, topic: str, markdown: str) -> None:
    """Extract entity facts from the fresh report and store in the palace.

    Runs on every completed job (not just rated ones). Quality starts at 0.4
    and is boosted to up to 1.0 when the user later rates the job.
    """
    try:
        facts = extract_facts_from_report(markdown)
        if facts:
            remember_entity_facts(topic=topic, facts=facts)
            log.info("Auto-stored %d entity facts for topic '%s'", len(facts), topic)
    except Exception as exc:  # noqa: BLE001
        log.warning("_auto_consolidate failed: %s", exc)


# ---------------------------------------------------------------------------
# helper so soldato can check the budget without importing settings directly
# ---------------------------------------------------------------------------


def _get_max_sources() -> int:
    from scrapfather.config import get_settings
    return get_settings().max_sources_per_job


# Patch repo with the helper so soldato can call it
repo.get_settings_max_sources = _get_max_sources  # type: ignore[attr-defined]
