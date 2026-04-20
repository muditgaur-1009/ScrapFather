export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

export type Job = {
  id: string;
  topic: string;
  status: "queued" | "planning" | "scraping" | "writing" | "done" | "failed";
  input_type: "query" | "url";
  created_at: number;
  finished_at: number | null;
  error: string | null;
};

export type FeedbackPayload = {
  overall_rating: number;           // 1-5
  section_ratings?: Record<string, number>;
  comment?: string;
};

export type Report = {
  status: Job["status"];
  ready: boolean;
  markdown: string | null;
  citations?: { n: number; source_id: string; url: string; title: string }[];
};

export async function createJob(topic: string): Promise<Job> {
  const res = await fetch(`${API_BASE}/jobs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ topic }),
  });
  if (!res.ok) throw new Error(`create job failed: ${res.status}`);
  return res.json();
}

export async function getJob(id: string): Promise<Job> {
  const res = await fetch(`${API_BASE}/jobs/${id}`);
  if (!res.ok) throw new Error(`get job failed: ${res.status}`);
  return res.json();
}

export async function getReport(id: string): Promise<Report> {
  const res = await fetch(`${API_BASE}/jobs/${id}/report`);
  return res.json();
}

export async function submitFeedback(id: string, payload: FeedbackPayload): Promise<void> {
  await fetch(`${API_BASE}/jobs/${id}/feedback`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
}
