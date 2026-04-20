"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AgentLoader } from "@/components/AgentLoader";
import { FeedbackPanel } from "@/components/FeedbackPanel";
import { ReportViewer } from "@/components/ReportViewer";
import { API_BASE, getJob, getReport, type Job, type Report } from "@/lib/api";
import type { AgentEvent } from "@/components/JobStream";

type Props = { params: Promise<{ id: string }> };

/** Pull ## headings from markdown for per-section feedback */
function extractSections(markdown: string): string[] {
  return [...markdown.matchAll(/^##\s+(.+)$/gm)]
    .map((m) => m[1].trim())
    .filter((h) => !["conclusion", "references"].includes(h.toLowerCase()));
}

export default function JobPage({ params }: Props) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [seenAgents, setSeenAgents] = useState<Set<string>>(new Set());
  const [streamStatus, setStreamStatus] = useState<string | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [ended, setEnded] = useState(false);

  // resolve params
  useEffect(() => { params.then((p) => setJobId(p.id)); }, [params]);

  // initial job fetch
  useEffect(() => {
    if (!jobId) return;
    getJob(jobId).then(setJob).catch(() => {});
  }, [jobId]);

  // SSE stream
  useEffect(() => {
    if (!jobId) return;
    const es = new EventSource(`${API_BASE}/jobs/${jobId}/stream`);
    es.addEventListener("agent", (e) => {
      try {
        const parsed = JSON.parse((e as MessageEvent).data) as AgentEvent;
        setEvents((prev) => [...prev, parsed]);
        setSeenAgents((prev) => { const s = new Set(prev); s.add(parsed.agent); return s; });
      } catch { /* ignore */ }
    });
    es.addEventListener("end", (e) => {
      try {
        const parsed = JSON.parse((e as MessageEvent).data) as { status: string };
        setStreamStatus(parsed.status);
      } catch { /* ignore */ }
      setEnded(true);
      es.close();
    });
    es.onerror = () => { setEnded(true); es.close(); };
    return () => es.close();
  }, [jobId]);

  // fetch report when done
  useEffect(() => {
    if (!jobId || streamStatus !== "done") return;
    getReport(jobId).then(setReport).catch(() => {});
    getJob(jobId).then(setJob).catch(() => {});
  }, [jobId, streamStatus]);

  const status = streamStatus || job?.status || "queued";
  const sectionTitles = report?.markdown ? extractSections(report.markdown) : [];
  const isUrl = job?.input_type === "url";

  return (
    <main className="mx-auto max-w-4xl px-6 py-14">
      <header className="mb-8">
        <Link
          href="/"
          className="font-display text-xs uppercase tracking-[0.3em] text-goldDim hover:text-gold"
        >
          &larr; back to the Don
        </Link>

        <div className="mt-3 flex items-start gap-3">
          <h1 className="font-display text-3xl text-gold leading-snug">
            {job?.topic ?? "Research in progress..."}
          </h1>
          {isUrl && (
            <span className="mt-1 shrink-0 border border-goldDim/60 bg-paperLight px-2 py-0.5 font-display text-[10px] uppercase tracking-[0.2em] text-goldBright">
              🔗 URL
            </span>
          )}
        </div>
      </header>

      <div className="gold-divider mb-8" />

      <AgentLoader
        status={status}
        seenAgents={seenAgents}
        events={events}
        ended={ended}
      />

      {report?.ready && report.markdown ? (
        <>
          <ReportViewer markdown={report.markdown} />
          <FeedbackPanel jobId={jobId!} sectionTitles={sectionTitles} />
        </>
      ) : status === "done" ? (
        <p className="mt-10 italic text-inkDim">Fetching the dossier...</p>
      ) : null}

      {job?.error && (
        <div className="mt-8 border border-blood/60 bg-blood/10 p-4 text-sm text-ink">
          <p className="font-display text-blood">The family has bad news.</p>
          <p className="mt-2">{job.error}</p>
        </div>
      )}
    </main>
  );
}
