-- ScrapFather SQLite schema.
-- Requires the sqlite-vec extension loaded on the connection.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- one row per research request
CREATE TABLE IF NOT EXISTS jobs (
  id            TEXT PRIMARY KEY,
  topic         TEXT NOT NULL,
  status        TEXT NOT NULL,              -- queued|planning|scraping|writing|done|failed
  input_type    TEXT NOT NULL DEFAULT 'query', -- 'query' | 'url'
  created_at    INTEGER NOT NULL,
  finished_at   INTEGER,
  error         TEXT
);

-- every URL the agents touched, with provenance
CREATE TABLE IF NOT EXISTS sources (
  id            TEXT PRIMARY KEY,
  job_id        TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  url           TEXT NOT NULL,
  title         TEXT,
  domain        TEXT,
  fetched_at    INTEGER NOT NULL,
  raw_path      TEXT NOT NULL,
  word_count    INTEGER,
  tool          TEXT NOT NULL,
  quality_score REAL DEFAULT 0.5,           -- 0-1, updated by RLHF feedback
  UNIQUE(job_id, url)
);

-- chunked text for retrieval
CREATE TABLE IF NOT EXISTS chunks (
  id            INTEGER PRIMARY KEY,
  source_id     TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  ord           INTEGER NOT NULL,
  text          TEXT NOT NULL
);

-- vector index via sqlite-vec virtual table (nomic-embed-text = 768 dims)
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING vec0(
  chunk_id INTEGER PRIMARY KEY,
  embedding FLOAT[768]
);

-- live agent events for SSE + audit
CREATE TABLE IF NOT EXISTS events (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id        TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  ts            INTEGER NOT NULL,
  agent         TEXT NOT NULL,              -- consigliere|soldato|ghostwriter|system
  kind          TEXT NOT NULL,              -- thought|tool_call|tool_result|status
  payload       TEXT NOT NULL               -- JSON
);

-- final report
CREATE TABLE IF NOT EXISTS reports (
  job_id        TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  markdown      TEXT NOT NULL,
  citations     TEXT NOT NULL,              -- JSON array of {n, source_id, url, title}
  created_at    INTEGER NOT NULL
);

-- RLHF: human feedback on completed reports
-- overall_rating: 1-5 stars; section_ratings: JSON map of {section_title -> 1-5}
CREATE TABLE IF NOT EXISTS feedback (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id          TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  overall_rating  INTEGER NOT NULL CHECK(overall_rating BETWEEN 1 AND 5),
  section_ratings TEXT,                     -- JSON: {"section_title": 1-5, ...}
  comment         TEXT,
  created_at      INTEGER NOT NULL
);

-- Cross-job memory: facts, good sources, and plan patterns the system learns
-- Populated both from high-rated jobs (RLHF) and automatically from well-scraped runs
CREATE TABLE IF NOT EXISTS memories (
  id          TEXT PRIMARY KEY,             -- uuid
  kind        TEXT NOT NULL,               -- 'source_quality' | 'entity_fact' | 'plan_pattern'
  topic_hint  TEXT NOT NULL,               -- used for fuzzy matching to similar future queries
  content     TEXT NOT NULL,               -- JSON payload varies by kind (see memory module)
  quality     REAL NOT NULL DEFAULT 0.5,   -- 0-1; boosted by positive RLHF feedback
  created_at  INTEGER NOT NULL,
  last_used   INTEGER,
  use_count   INTEGER NOT NULL DEFAULT 0
);

-- Vector index for cross-job memory retrieval
CREATE VIRTUAL TABLE IF NOT EXISTS memory_vectors USING vec0(
  memory_id TEXT PRIMARY KEY,
  embedding  FLOAT[768]
);

CREATE INDEX IF NOT EXISTS idx_sources_job       ON sources(job_id);
CREATE INDEX IF NOT EXISTS idx_events_job_ts     ON events(job_id, ts);
CREATE INDEX IF NOT EXISTS idx_chunks_source     ON chunks(source_id);
CREATE INDEX IF NOT EXISTS idx_feedback_job      ON feedback(job_id);
CREATE INDEX IF NOT EXISTS idx_memories_kind     ON memories(kind);
CREATE INDEX IF NOT EXISTS idx_memories_quality  ON memories(quality DESC);
