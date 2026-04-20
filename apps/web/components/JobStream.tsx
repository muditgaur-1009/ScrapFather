"use client";

import { useEffect, useRef, useState } from "react";
import { API_BASE } from "@/lib/api";

export type AgentEvent = {
  id: number;
  ts: number;
  agent: string;
  kind: string;
  payload: Record<string, unknown>;
};

type Props = {
  jobId: string;
  onStatusChange?: (status: string) => void;
  onAgentSeen?: (agent: string) => void;
};

export function JobStream({ jobId, onStatusChange, onAgentSeen }: Props) {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [ended, setEnded] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const es = new EventSource(`${API_BASE}/jobs/${jobId}/stream`);
    es.addEventListener("agent", (e) => {
      try {
        const parsed = JSON.parse((e as MessageEvent).data) as AgentEvent;
        setEvents((prev) => [...prev, parsed]);
        if (onAgentSeen) onAgentSeen(parsed.agent);
      } catch {
        /* ignore */
      }
    });
    es.addEventListener("end", (e) => {
      try {
        const parsed = JSON.parse((e as MessageEvent).data) as { status: string };
        if (onStatusChange) onStatusChange(parsed.status);
      } catch {
        /* ignore */
      }
      setEnded(true);
      setAutoScroll(false);
      es.close();
    });
    es.onerror = () => {
      setEnded(true);
      setAutoScroll(false);
      es.close();
    };
    return () => es.close();
  }, [jobId, onAgentSeen, onStatusChange]);

  useEffect(() => {
    if (!autoScroll || ended) return;
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [events, autoScroll, ended]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    // If the user scrolls away from the bottom, permanently disable auto-scroll
    if (distanceFromBottom > 16 && autoScroll) {
      setAutoScroll(false);
    }
  };

  return (
    <div className="border border-goldDim/30 bg-paper/60 p-4">
      <p className="mb-2 font-display text-xs uppercase tracking-[0.3em] text-goldDim">
        Wire
      </p>
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="max-h-64 overflow-y-auto text-sm leading-relaxed"
      >
        {events.length === 0 && (
          <p className="italic text-inkDim/60">Waiting for the family to check in...</p>
        )}
        {events.map((e, index) => (
          <div key={`${e.id}-${index}`} className="mb-1">
            <span className="font-display text-xs uppercase text-goldDim">
              [{e.agent}]
            </span>{" "}
            <span className="text-ink">{formatPayload(e.kind, e.payload)}</span>
          </div>
        ))}
        {ended && (
          <p className="mt-3 italic text-goldBright">— end of transmission —</p>
        )}
      </div>
    </div>
  );
}

function formatPayload(kind: string, payload: Record<string, unknown>): string {
  if (kind === "status") return String(payload.msg ?? "");
  if (kind === "tool_call") {
    const tool = payload.tool as string | undefined;
    const arg = (payload.query ?? payload.url ?? "") as string;
    return `-> ${tool ?? "?"}(${arg})`;
  }
  if (kind === "tool_result") {
    return `<- ${JSON.stringify(payload)}`;
  }
  if (kind === "thought") {
    return `thinking: ${JSON.stringify(payload).slice(0, 160)}`;
  }
  return `${kind} ${JSON.stringify(payload).slice(0, 160)}`;
}
