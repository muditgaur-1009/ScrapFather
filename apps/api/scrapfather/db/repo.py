"""SQLite repository layer: connection management + typed CRUD helpers.

We use a single SQLite database file (configured via `DB_PATH`) with the
sqlite-vec extension loaded per connection. The connection is opened on
demand; callers must close it (or use the `connect()` context manager).
"""

from __future__ import annotations

import json
import sqlite3
import struct
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

import sqlite_vec

from scrapfather.config import get_settings

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


# ---------------------------------------------------------------------------
# connection
# ---------------------------------------------------------------------------


def _connect_raw(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path), isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db() -> None:
    """Create schema if missing. Idempotent."""
    settings = get_settings()
    settings.ensure_dirs()
    con = _connect_raw(settings.db_path)
    try:
        con.executescript(_SCHEMA_PATH.read_text(encoding="utf-8"))
        _migrate_schema(con)
    finally:
        con.close()


def _migrate_schema(con: sqlite3.Connection) -> None:
    """Apply minimal in-place migrations for older local DB files."""
    job_columns = {
        row["name"]
        for row in con.execute("PRAGMA table_info(jobs)").fetchall()
    }
    if "input_type" not in job_columns:
        con.execute("ALTER TABLE jobs ADD COLUMN input_type TEXT NOT NULL DEFAULT 'query'")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    settings = get_settings()
    con = _connect_raw(settings.db_path)
    try:
        yield con
    finally:
        con.close()


# ---------------------------------------------------------------------------
# vector helpers
# ---------------------------------------------------------------------------


def serialize_vector(vec: Iterable[float]) -> bytes:
    """sqlite-vec accepts raw little-endian float32 blobs."""
    floats = list(vec)
    return struct.pack(f"<{len(floats)}f", *floats)


# ---------------------------------------------------------------------------
# jobs
# ---------------------------------------------------------------------------


def create_job(topic: str, input_type: str = "query") -> str:
    job_id = str(uuid.uuid4())
    now = int(time.time())
    with connect() as con:
        con.execute(
            "INSERT INTO jobs(id, topic, status, input_type, created_at) VALUES (?, ?, ?, ?, ?)",
            (job_id, topic, "queued", input_type, now),
        )
    return job_id


def set_job_status(job_id: str, status: str, *, error: str | None = None) -> None:
    with connect() as con:
        if status in ("done", "failed"):
            con.execute(
                "UPDATE jobs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
                (status, int(time.time()), error, job_id),
            )
        else:
            con.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))


def get_job(job_id: str) -> dict[str, Any] | None:
    with connect() as con:
        row = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# sources + chunks
# ---------------------------------------------------------------------------


def insert_source(
    *,
    job_id: str,
    url: str,
    title: str | None,
    domain: str | None,
    raw_path: str,
    word_count: int,
    tool: str,
) -> str:
    source_id = str(uuid.uuid4())
    now = int(time.time())
    with connect() as con:
        con.execute(
            """
            INSERT OR IGNORE INTO sources
                (id, job_id, url, title, domain, fetched_at, raw_path, word_count, tool)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (source_id, job_id, url, title, domain, now, raw_path, word_count, tool),
        )
        # In case of INSERT OR IGNORE collision on (job_id, url), fetch the existing id.
        row = con.execute(
            "SELECT id FROM sources WHERE job_id = ? AND url = ?",
            (job_id, url),
        ).fetchone()
    return row["id"] if row else source_id


def insert_chunks(source_id: str, chunks: list[tuple[str, list[float]]]) -> None:
    """Insert (text, embedding) pairs for a source in one transaction."""
    if not chunks:
        return
    with connect() as con:
        con.execute("BEGIN")
        try:
            for ord_idx, (text, emb) in enumerate(chunks):
                cur = con.execute(
                    "INSERT INTO chunks(source_id, ord, text) VALUES (?, ?, ?)",
                    (source_id, ord_idx, text),
                )
                chunk_id = cur.lastrowid
                con.execute(
                    "INSERT INTO chunk_vectors(chunk_id, embedding) VALUES (?, ?)",
                    (chunk_id, serialize_vector(emb)),
                )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise


def recall_chunks(
    job_id: str,
    query_embedding: list[float],
    *,
    k: int = 6,
) -> list[dict[str, Any]]:
    """Vector search restricted to the given job's sources."""
    q = serialize_vector(query_embedding)
    with connect() as con:
        rows = con.execute(
            """
            SELECT
                c.id      AS chunk_id,
                c.text    AS text,
                c.source_id AS source_id,
                s.url     AS url,
                s.title   AS title,
                v.distance AS distance
            FROM chunk_vectors v
            JOIN chunks c  ON c.id = v.chunk_id
            JOIN sources s ON s.id = c.source_id
            WHERE v.embedding MATCH ?
              AND k = ?
              AND s.job_id = ?
            ORDER BY v.distance
            """,
            (q, k, job_id),
        ).fetchall()
    return [dict(r) for r in rows]


def list_job_sources(job_id: str) -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            "SELECT * FROM sources WHERE job_id = ? ORDER BY fetched_at",
            (job_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# events (live agent log)
# ---------------------------------------------------------------------------


def append_event(job_id: str, agent: str, kind: str, payload: dict[str, Any]) -> int:
    with connect() as con:
        cur = con.execute(
            "INSERT INTO events(job_id, ts, agent, kind, payload) VALUES (?, ?, ?, ?, ?)",
            (job_id, int(time.time() * 1000), agent, kind, json.dumps(payload)),
        )
        return cur.lastrowid


def read_events_after(job_id: str, last_id: int) -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            "SELECT * FROM events WHERE job_id = ? AND id > ? ORDER BY id",
            (job_id, last_id),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------


def save_report(job_id: str, markdown: str, citations: list[dict[str, Any]]) -> None:
    with connect() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO reports(job_id, markdown, citations, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (job_id, markdown, json.dumps(citations), int(time.time())),
        )


def get_report(job_id: str) -> dict[str, Any] | None:
    with connect() as con:
        row = con.execute("SELECT * FROM reports WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["citations"] = json.loads(d["citations"])
        return d


# ---------------------------------------------------------------------------
# maintenance
# ---------------------------------------------------------------------------


def vacuum_old_jobs(days: int) -> int:
    """Delete jobs older than `days` and their raw files. Returns count deleted."""
    settings = get_settings()
    cutoff = int(time.time()) - days * 86400
    deleted = 0
    with connect() as con:
        rows = con.execute(
            "SELECT id FROM jobs WHERE created_at < ?", (cutoff,)
        ).fetchall()
        job_ids = [r["id"] for r in rows]
        if not job_ids:
            return 0
        # Collect raw paths first.
        placeholders = ",".join("?" * len(job_ids))
        raw_rows = con.execute(
            f"SELECT raw_path FROM sources WHERE job_id IN ({placeholders})",
            job_ids,
        ).fetchall()
        # Cascade delete via FK.
        con.execute(f"DELETE FROM jobs WHERE id IN ({placeholders})", job_ids)
        deleted = len(job_ids)
    for r in raw_rows:
        rp = Path(r["raw_path"])
        p = rp if rp.is_absolute() else settings.raw_dir / rp
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
    return deleted


# ---------------------------------------------------------------------------
# RLHF feedback
# ---------------------------------------------------------------------------


def save_feedback(
    job_id: str,
    overall_rating: int,
    *,
    section_ratings: dict[str, int] | None = None,
    comment: str | None = None,
) -> int:
    """Persist a user's rating for a completed research report. Returns row id."""
    now = int(time.time())
    with connect() as con:
        cur = con.execute(
            """
            INSERT INTO feedback(job_id, overall_rating, section_ratings, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                job_id,
                max(1, min(5, int(overall_rating))),
                json.dumps(section_ratings) if section_ratings else None,
                comment,
                now,
            ),
        )
        row_id = cur.lastrowid

    # Propagate rating signal to sources so future jobs can prefer good domains.
    _apply_feedback_to_sources(job_id, overall_rating)
    return row_id


def _apply_feedback_to_sources(job_id: str, rating: int) -> None:
    """Scale source quality scores toward the job rating (soft update)."""
    # Map rating 1-5 → quality signal 0.0-1.0
    signal = (rating - 1) / 4.0
    with connect() as con:
        con.execute(
            """
            UPDATE sources
            SET quality_score = 0.7 * quality_score + 0.3 * ?
            WHERE job_id = ?
            """,
            (signal, job_id),
        )


def get_feedback(job_id: str) -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            "SELECT * FROM feedback WHERE job_id = ? ORDER BY created_at DESC",
            (job_id,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("section_ratings"):
            d["section_ratings"] = json.loads(d["section_ratings"])
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# cross-job memory
# ---------------------------------------------------------------------------


def upsert_memory(
    memory_id: str,
    *,
    kind: str,
    topic_hint: str,
    content: dict[str, Any],
    quality: float,
    embedding: list[float],
) -> None:
    """Insert or update a cross-job memory entry with its vector."""
    now = int(time.time())
    with connect() as con:
        con.execute("BEGIN")
        try:
            con.execute(
                """
                INSERT INTO memories(id, kind, topic_hint, content, quality, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    content     = excluded.content,
                    quality     = 0.6 * memories.quality + 0.4 * excluded.quality,
                    last_used   = excluded.created_at
                """,
                (memory_id, kind, topic_hint, json.dumps(content), quality, now),
            )
            # upsert vector
            con.execute(
                "DELETE FROM memory_vectors WHERE memory_id = ?", (memory_id,)
            )
            con.execute(
                "INSERT INTO memory_vectors(memory_id, embedding) VALUES (?, ?)",
                (memory_id, serialize_vector(embedding)),
            )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise


def recall_memories(
    query_embedding: list[float],
    *,
    kind: str | None = None,
    k: int = 8,
    min_quality: float = 0.3,
) -> list[dict[str, Any]]:
    """Retrieve top-k cross-job memories nearest to query_embedding."""
    q = serialize_vector(query_embedding)
    kind_filter = "AND m.kind = ?" if kind else ""
    params: list[Any] = [q, k]
    if kind:
        params.append(kind)
    params.append(min_quality)
    with connect() as con:
        rows = con.execute(
            f"""
            SELECT
                m.id, m.kind, m.topic_hint, m.content, m.quality,
                m.use_count, v.distance
            FROM memory_vectors v
            JOIN memories m ON m.id = v.memory_id
            WHERE v.embedding MATCH ?
              AND k = ?
              {kind_filter}
              AND m.quality >= ?
            ORDER BY v.distance
            """,
            params,
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["content"] = json.loads(d["content"])
        out.append(d)
    # Bump use count
    if out:
        ids = [r["id"] for r in out]
        ph = ",".join("?" * len(ids))
        with connect() as con:
            con.execute(
                f"UPDATE memories SET use_count = use_count + 1, last_used = ? WHERE id IN ({ph})",
                [int(time.time()), *ids],
            )
    return out


def boost_memory_quality(memory_id: str, delta: float = 0.1) -> None:
    """Called when a memory was used in a high-rated job."""
    with connect() as con:
        con.execute(
            "UPDATE memories SET quality = MIN(1.0, quality + ?) WHERE id = ?",
            (delta, memory_id),
        )


def get_top_sources_for_domain(domain: str, *, limit: int = 5) -> list[dict[str, Any]]:
    """Return historically high-quality sources from a domain (across all jobs)."""
    with connect() as con:
        rows = con.execute(
            """
            SELECT url, title, domain, quality_score, tool
            FROM sources
            WHERE domain = ?
            ORDER BY quality_score DESC, fetched_at DESC
            LIMIT ?
            """,
            (domain, limit),
        ).fetchall()
    return [dict(r) for r in rows]
