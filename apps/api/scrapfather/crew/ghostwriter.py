"""Il Ghostwriter - synthesizer. Reads saved sources and writes a cited report.

For each sub-question produced by Consigliere we vector-retrieve relevant
chunks (scoped to the current job) and ask the LLM to write a grounded
paragraph with `[n]` citation markers pointing into a locally-assembled
numbered-reference list.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable

from scrapfather.crew.consigliere import ResearchPlan
from scrapfather.crew.soldato import ScrapedSource
from scrapfather.db import repo
from scrapfather.llm import get_embedder, get_llm

log = logging.getLogger(__name__)


@dataclass
class Citation:
    n: int
    source_id: str
    url: str
    title: str


@dataclass
class WrittenReport:
    markdown: str
    citations: list[Citation]


# ---------------------------------------------------------------------------
# citation map
# ---------------------------------------------------------------------------


def _build_citation_map(sources: list[ScrapedSource]) -> dict[str, Citation]:
    """Assign a stable [1], [2], ... numbering for all sources in fetch order."""
    cmap: dict[str, Citation] = {}
    for i, s in enumerate(sources, start=1):
        cmap[s.source_id] = Citation(n=i, source_id=s.source_id, url=s.url, title=s.title)
    return cmap


# ---------------------------------------------------------------------------
# per-section writing
# ---------------------------------------------------------------------------


_SECTION_SYSTEM = """You are Il Ghostwriter, the family's writer. You write \
short, factual, grounded research paragraphs in plain prose. You always cite \
your evidence using bracket markers like [1], [2] that correspond to the \
numbered source snippets given to you. If none of the snippets support a \
claim, say so briefly instead of inventing facts. Never include a reference \
list - that is added automatically."""


_SECTION_USER = """Research topic: {topic}

Sub-question to answer in this section: {question}

Relevant evidence (numbered):
{evidence}

Write 1-3 paragraphs of plain Markdown prose that answer the sub-question, \
grounded only in the evidence above. Use [n] citation markers after the \
specific claims they support. Do not output a heading, just the paragraphs."""


def _format_evidence(
    chunks: list[dict[str, Any]], citation_map: dict[str, Citation]
) -> tuple[str, list[int]]:
    lines = []
    used_ns: list[int] = []
    for c in chunks:
        cit = citation_map.get(c["source_id"])
        if not cit:
            continue
        used_ns.append(cit.n)
        text = c["text"].strip().replace("\n", " ")
        if len(text) > 600:
            text = text[:600] + "..."
        lines.append(f"[{cit.n}] ({cit.title or cit.url}) {text}")
    return "\n\n".join(lines), used_ns


def _write_section(
    *,
    topic: str,
    question: str,
    chunks: list[dict[str, Any]],
    citation_map: dict[str, Citation],
) -> tuple[str, set[int]]:
    evidence, _ = _format_evidence(chunks, citation_map)
    if not evidence:
        return (
            "*No relevant sources were found to answer this sub-question.*",
            set(),
        )
    llm = get_llm()
    messages = [
        {"role": "system", "content": _SECTION_SYSTEM},
        {
            "role": "user",
            "content": _SECTION_USER.format(
                topic=topic, question=question, evidence=evidence
            ),
        },
    ]
    try:
        body = llm.call(messages=messages)
        if not isinstance(body, str):
            body = str(body)
    except Exception as exc:  # noqa: BLE001
        log.warning("Ghostwriter LLM call failed: %s", exc)
        body = "*(section could not be generated)*"

    used = {int(m.group(1)) for m in re.finditer(r"\[(\d+)\]", body)}
    return body.strip(), used


# ---------------------------------------------------------------------------
# report assembly
# ---------------------------------------------------------------------------


def write_report(
    *,
    job_id: str,
    plan: ResearchPlan,
    sources: list[ScrapedSource],
    emit: Callable[[str, str, dict[str, Any]], None],
) -> WrittenReport:
    citation_map = _build_citation_map(sources)
    embedder = get_embedder()

    section_texts: list[str] = []
    all_used: set[int] = set()

    for question in plan.questions:
        emit("status", "ghostwriter", {"msg": f"Writing: {question}"})
        chunks: list[dict[str, Any]] = []
        if sources:
            q_emb = embedder.embed(question)
            chunks = repo.recall_chunks(job_id, q_emb, k=6)
        body, used = _write_section(
            topic=plan.topic,
            question=question,
            chunks=chunks,
            citation_map=citation_map,
        )
        all_used.update(used)
        section_texts.append(f"## {question}\n\n{body}")

    # Intro + conclusion
    intro = f"# {plan.topic.title()}\n\n*A ScrapFather research dossier.*\n"
    conclusion = (
        "## Conclusion\n\n"
        "This dossier was compiled automatically by ScrapFather's agents. "
        f"It draws on {len(sources)} source{'s' if len(sources) != 1 else ''} "
        "gathered from the open web; each numbered bracket above points into "
        "the references below. Treat this as a starting point for deeper study, "
        "not the final word."
    )

    # References - only those actually cited, in original numbering.
    used_citations = sorted(
        (c for c in citation_map.values() if c.n in all_used),
        key=lambda c: c.n,
    )
    if not used_citations:
        # If the model cited nothing, list all sources anyway so the user has provenance.
        used_citations = sorted(citation_map.values(), key=lambda c: c.n)

    refs_lines = ["## References"]
    for c in used_citations:
        title = c.title or c.url
        refs_lines.append(f"[{c.n}] [{title}]({c.url})")
    references = "\n\n".join(refs_lines)

    markdown = "\n\n".join([intro, *section_texts, conclusion, references])
    return WrittenReport(markdown=markdown, citations=list(citation_map.values()))
