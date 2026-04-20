"""DB + sqlite-vec integration tests. No network, no LLM."""

from __future__ import annotations

import random

from scrapfather.db import repo


def _fake_emb(seed: int, dim: int = 768) -> list[float]:
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(dim)]


def test_create_job_round_trip() -> None:
    job_id = repo.create_job("test topic")
    job = repo.get_job(job_id)
    assert job is not None
    assert job["topic"] == "test topic"
    assert job["status"] == "queued"

    repo.set_job_status(job_id, "planning")
    assert repo.get_job(job_id)["status"] == "planning"

    repo.set_job_status(job_id, "done")
    assert repo.get_job(job_id)["status"] == "done"
    assert repo.get_job(job_id)["finished_at"] is not None


def test_sources_chunks_and_recall() -> None:
    job_id = repo.create_job("vec test")

    src1 = repo.insert_source(
        job_id=job_id,
        url="https://example.com/a",
        title="Alpha",
        domain="example.com",
        raw_path="raw/a.md",
        word_count=100,
        tool="test",
    )
    src2 = repo.insert_source(
        job_id=job_id,
        url="https://example.com/b",
        title="Beta",
        domain="example.com",
        raw_path="raw/b.md",
        word_count=200,
        tool="test",
    )

    repo.insert_chunks(
        src1,
        [
            ("alpha chunk one about coffee machines", _fake_emb(1)),
            ("alpha chunk two about steam pressure", _fake_emb(2)),
        ],
    )
    repo.insert_chunks(
        src2,
        [("beta chunk one about cappuccino", _fake_emb(3))],
    )

    # sanity: vector search returns something
    results = repo.recall_chunks(job_id, _fake_emb(1), k=3)
    assert len(results) >= 1
    assert all("source_id" in r for r in results)

    # list sources
    sources = repo.list_job_sources(job_id)
    assert len(sources) == 2


def test_events_append_and_tail() -> None:
    job_id = repo.create_job("events")
    ids = []
    for i in range(3):
        ids.append(repo.append_event(job_id, "soldato", "status", {"msg": f"step {i}"}))

    rows = repo.read_events_after(job_id, 0)
    assert len(rows) == 3
    assert rows[0]["agent"] == "soldato"
    assert rows[0]["payload"]["msg"] == "step 0"

    # tail after the first id -> 2 remaining
    rows = repo.read_events_after(job_id, ids[0])
    assert len(rows) == 2


def test_save_and_get_report() -> None:
    job_id = repo.create_job("report")
    repo.save_report(
        job_id,
        "# dossier\n\nbody",
        [{"n": 1, "source_id": "s1", "url": "https://x", "title": "X"}],
    )
    rpt = repo.get_report(job_id)
    assert rpt is not None
    assert rpt["markdown"].startswith("# dossier")
    assert rpt["citations"][0]["n"] == 1


def test_vacuum_old_jobs_noop_when_recent() -> None:
    repo.create_job("recent")
    deleted = repo.vacuum_old_jobs(days=30)
    assert deleted == 0
