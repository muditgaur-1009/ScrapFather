"""Il Consigliere - the planner.

Upgrades in this version:
  1. URL-aware: if the user pasted a URL instead of a topic, the plan is
     built around that seed URL rather than generic web searches.
  2. Memory-injected: relevant entity facts, high-quality sources, and
     past plan patterns from the memory palace are injected into the prompt,
     giving the LLM factual grounding without hallucination.
  3. Reflection mode: after Soldato finishes, Consigliere reviews the draft
     and flags any sub-question that wasn't answered (gap detection).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from scrapfather.crew.detect import DetectedInput
from scrapfather.llm import get_llm
from scrapfather.memory.palace import recall_for_planning


@dataclass
class ResearchPlan:
    topic: str
    questions: list[str]
    search_queries: list[str]
    seed_url: str | None = None         # set when input is a URL
    memory_context: dict = field(default_factory=dict)  # recall_for_planning result

    def to_dict(self) -> dict:
        return {
            "topic": self.topic,
            "questions": self.questions,
            "search_queries": self.search_queries,
            "seed_url": self.seed_url,
        }


# ---------------------------------------------------------------------------
# prompt templates
# ---------------------------------------------------------------------------

_SYSTEM_BASE = """You are Il Consigliere, the trusted advisor to the Don. \
You decompose a research topic into a focused research plan. \
You output ONLY a JSON object — no prose, no markdown fences — matching:

{{
  "questions": ["...", "..."],
  "search_queries": ["...", "..."]
}}

Rules:
- Produce 4 to 6 sub-questions that together cover the topic.
- Produce 4 to 6 diverse web search queries (mix broad and specific).
- Each entry is a plain string; no numbering.
- Use the memory context below to avoid re-researching known facts and to
  prefer queries that go beyond what the family already knows.
- Output must be valid JSON — nothing else."""

_MEMORY_BLOCK = """
Known facts from previous research (use these; do NOT re-confirm them):
{facts}

Previously reliable sources (prefer these domains when possible):
{sources}

Past plan skeleton for similar topic (adapt if relevant, ignore if not):
{plan}
"""

_USER_TEMPLATE_QUERY = """Topic: {topic}

{memory_section}

Return the JSON plan now."""

_USER_TEMPLATE_URL = """The user provided a specific URL to analyse: {url}

Build a research plan that:
1. Includes this URL as the PRIMARY source (Soldato will scrape it first).
2. Generates sub-questions to understand the content of that page.
3. Generates search queries to find context, background, and alternative
   perspectives around the topic at that URL.

{memory_section}

Return the JSON plan now."""


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object found in Consigliere output")
    return json.loads(match.group(0))


def _fallback_plan(detected: DetectedInput) -> ResearchPlan:
    topic = detected.topic
    if detected.seed_url:
        return ResearchPlan(
            topic=topic,
            questions=[
                f"What is the main content of {topic}?",
                "Who is the author or organization behind this page?",
                "What claims or data does this source make?",
                "What context or background explains this page?",
            ],
            search_queries=[
                f"site:{topic.split('/')[2] if '/' in topic else topic} overview",
                f"{topic} background",
                f"{topic} analysis",
                f"{topic} related topics",
            ],
            seed_url=detected.seed_url,
        )
    return ResearchPlan(
        topic=topic,
        questions=[
            f"What is {topic}?",
            f"What is the history and origin of {topic}?",
            f"What are the key concepts, people, or components of {topic}?",
            f"What are the current developments or debates around {topic}?",
        ],
        search_queries=[
            f"{topic} overview",
            f"{topic} history",
            f"{topic} explained",
            f"{topic} latest developments",
        ],
    )


# ---------------------------------------------------------------------------
# memory context formatting
# ---------------------------------------------------------------------------


def _format_memory_section(ctx: dict) -> str:
    facts = ctx.get("entity_facts") or []
    sources = ctx.get("good_sources") or []
    plan_tmpl = ctx.get("plan_template")

    if not facts and not sources and not plan_tmpl:
        return ""

    facts_text = "\n".join(f"- {f}" for f in facts[:6]) if facts else "(none yet)"
    sources_text = (
        "\n".join(f"- {s.get('domain', s.get('url', ''))}: {s.get('title', '')}" for s in sources[:5])
        if sources
        else "(none yet)"
    )
    plan_text = (
        json.dumps(plan_tmpl, ensure_ascii=False) if plan_tmpl else "(none)"
    )

    return _MEMORY_BLOCK.format(
        facts=facts_text, sources=sources_text, plan=plan_text
    )


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def build_plan(detected: DetectedInput) -> ResearchPlan:
    """Build a research plan from a DetectedInput (URL or query)."""
    topic = detected.topic

    # Recall relevant memories (entity facts, good sources, past plans).
    try:
        mem_ctx = recall_for_planning(topic)
    except Exception:  # noqa: BLE001
        mem_ctx = {"entity_facts": [], "good_sources": [], "plan_template": None}

    mem_section = _format_memory_section(mem_ctx)

    if detected.seed_url:
        user_msg = _USER_TEMPLATE_URL.format(url=detected.seed_url, memory_section=mem_section)
    else:
        user_msg = _USER_TEMPLATE_QUERY.format(topic=topic, memory_section=mem_section)

    llm = get_llm()
    messages = [
        {"role": "system", "content": _SYSTEM_BASE},
        {"role": "user", "content": user_msg},
    ]

    try:
        raw = llm.call(messages=messages)
    except Exception:  # noqa: BLE001
        return _fallback_plan(detected)

    try:
        data = _extract_json(raw if isinstance(raw, str) else str(raw))
        questions = [str(q).strip() for q in data.get("questions", []) if str(q).strip()]
        queries = [str(q).strip() for q in data.get("search_queries", []) if str(q).strip()]
        if not questions or not queries:
            return _fallback_plan(detected)
        return ResearchPlan(
            topic=topic,
            questions=questions[:6],
            search_queries=queries[:6],
            seed_url=detected.seed_url,
            memory_context=mem_ctx,
        )
    except Exception:  # noqa: BLE001
        return _fallback_plan(detected)


# ---------------------------------------------------------------------------
# reflection: gap detection after Soldato finishes
# ---------------------------------------------------------------------------

_REFLECT_SYSTEM = """You are Il Consigliere. The Soldato has finished scraping. \
Review whether the research so far covers all sub-questions. \
Output ONLY a JSON object — no prose:

{{
  "answered": ["question that was answered", ...],
  "gaps": ["unanswered question", ...]
}}"""

_REFLECT_USER = """Sub-questions from the plan:
{questions}

Summary of what was found (source titles):
{source_titles}

Return the JSON gap analysis now."""


def detect_gaps(
    *,
    plan: ResearchPlan,
    source_titles: list[str],
) -> list[str]:
    """Ask the LLM whether any sub-questions are still unanswered.

    Returns a list of gap questions to search again. Empty list = no gaps.
    """
    if not plan.questions or not source_titles:
        return []

    llm = get_llm()
    q_list = "\n".join(f"- {q}" for q in plan.questions)
    titles_text = "\n".join(f"- {t}" for t in source_titles[:15])

    messages = [
        {"role": "system", "content": _REFLECT_SYSTEM},
        {"role": "user", "content": _REFLECT_USER.format(
            questions=q_list, source_titles=titles_text
        )},
    ]
    try:
        raw = llm.call(messages=messages)
        data = _extract_json(raw if isinstance(raw, str) else str(raw))
        gaps = [str(g).strip() for g in data.get("gaps", []) if str(g).strip()]
        return gaps[:3]  # cap so we don't spiral
    except Exception:  # noqa: BLE001
        return []
