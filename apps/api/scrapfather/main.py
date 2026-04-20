"""FastAPI entry point for ScrapFather."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from scrapfather.config import get_settings
from scrapfather.crew.detect import detect_input
from scrapfather.db import repo
from scrapfather.memory.palace import consolidate_after_feedback
from scrapfather.tools.mcp_adapter import get_mcp_registry
from scrapfather.workers.runner import start_job

log = logging.getLogger("scrapfather")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    get_settings().ensure_dirs()
    repo.init_db()
    # MCP servers are optional. If they fail, the native tools still work.
    mcp = get_mcp_registry()
    try:
        mcp.start()
        log.info("MCP registry started with %d tools", len(mcp.tools()))
    except Exception as exc:  # noqa: BLE001
        log.warning("MCP registry could not start: %s", exc)
    try:
        yield
    finally:
        try:
            mcp.stop()
        except Exception:  # noqa: BLE001
            pass


app = FastAPI(title="ScrapFather", version="0.1.0", lifespan=lifespan)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)


# ---------------------------------------------------------------------------
# schemas
# ---------------------------------------------------------------------------


class CreateJobRequest(BaseModel):
    topic: str = Field(..., min_length=3, max_length=400)


class JobResponse(BaseModel):
    id: str
    topic: str
    status: str
    input_type: str = "query"
    created_at: int
    finished_at: int | None = None
    error: str | None = None


class FeedbackRequest(BaseModel):
    overall_rating: int = Field(..., ge=1, le=5, description="1-5 stars")
    section_ratings: dict[str, int] | None = Field(
        None, description="Optional per-section ratings: {section_title: 1-5}"
    )
    comment: str | None = Field(None, max_length=1000)


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/jobs", response_model=JobResponse)
def create_job(req: CreateJobRequest) -> JobResponse:
    detected = detect_input(req.topic)
    job_id = repo.create_job(detected.topic, input_type=detected.input_type)
    start_job(job_id, detected.topic)
    job = repo.get_job(job_id)
    assert job is not None
    return JobResponse(**job)


@app.post("/jobs/{job_id}/feedback")
def submit_feedback(job_id: str, req: FeedbackRequest) -> JSONResponse:
    """RLHF endpoint: user rates a completed report. Updates memory palace."""
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job["status"] != "done":
        raise HTTPException(status_code=400, detail="can only rate completed jobs")

    row_id = repo.save_feedback(
        job_id,
        req.overall_rating,
        section_ratings=req.section_ratings,
        comment=req.comment,
    )
    # Fire-and-forget: update memory palace in the background
    import threading
    t = threading.Thread(
        target=consolidate_after_feedback,
        args=(job_id, req.overall_rating),
        daemon=True,
        name=f"rlhf-{job_id[:8]}",
    )
    t.start()

    return JSONResponse({"ok": True, "feedback_id": row_id, "rating": req.overall_rating})


@app.get("/jobs/{job_id}/feedback")
def get_feedback(job_id: str) -> JSONResponse:
    if not repo.get_job(job_id):
        raise HTTPException(status_code=404, detail="job not found")
    return JSONResponse({"feedback": repo.get_feedback(job_id)})


@app.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str) -> JobResponse:
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return JobResponse(**job)


@app.get("/jobs/{job_id}/sources")
def get_job_sources(job_id: str) -> dict:
    if not repo.get_job(job_id):
        raise HTTPException(status_code=404, detail="job not found")
    return {"sources": repo.list_job_sources(job_id)}


@app.get("/jobs/{job_id}/report")
def get_job_report(job_id: str) -> JSONResponse:
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    report = repo.get_report(job_id)
    if not report:
        return JSONResponse(
            {"status": job["status"], "ready": False, "markdown": None},
            status_code=202 if job["status"] not in ("failed",) else 200,
        )
    return JSONResponse(
        {
            "status": job["status"],
            "ready": True,
            "markdown": report["markdown"],
            "citations": report["citations"],
        }
    )


@app.get("/jobs/{job_id}/stream")
async def stream_job_events(job_id: str) -> EventSourceResponse:
    if not repo.get_job(job_id):
        raise HTTPException(status_code=404, detail="job not found")

    async def event_gen() -> AsyncIterator[dict]:
        last_id = 0
        idle_ticks = 0
        while True:
            events = repo.read_events_after(job_id, last_id)
            for e in events:
                last_id = e["id"]
                yield {
                    "event": "agent",
                    "data": _safe_json(
                        {
                            "id": e["id"],
                            "ts": e["ts"],
                            "agent": e["agent"],
                            "kind": e["kind"],
                            "payload": e["payload"],
                        }
                    ),
                }
            job = repo.get_job(job_id)
            if job and job["status"] in ("done", "failed"):
                yield {"event": "end", "data": _safe_json({"status": job["status"]})}
                return
            if not events:
                idle_ticks += 1
                # safety cap: stop streaming after ~10 minutes idle
                if idle_ticks > 1200:
                    yield {"event": "end", "data": _safe_json({"status": "timeout"})}
                    return
            else:
                idle_ticks = 0
            await asyncio.sleep(0.5)

    return EventSourceResponse(event_gen())


def _safe_json(data: dict) -> str:
    import json

    return json.dumps(data, ensure_ascii=False, default=str)
