"""Background job runner. Each job runs in its own daemon thread and emits
events into the SQLite `events` table; SSE consumers tail that table.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from scrapfather.crew.crew import run_crew
from scrapfather.db import repo

log = logging.getLogger(__name__)


def _emit_factory(job_id: str):
    def emit(kind: str, agent: str, payload: dict[str, Any]) -> None:
        try:
            repo.append_event(job_id, agent, kind, payload)
        except Exception as exc:  # noqa: BLE001
            log.warning("failed to persist event for job %s: %s", job_id, exc)

    return emit


def start_job(job_id: str, topic: str) -> None:
    """Spawn a daemon thread that runs the full crew for the given job."""

    def _target() -> None:
        emit = _emit_factory(job_id)
        try:
            run_crew(job_id=job_id, topic=topic, emit=emit)
        except Exception:  # already logged by the crew
            pass

    t = threading.Thread(target=_target, name=f"job-{job_id[:8]}", daemon=True)
    t.start()
