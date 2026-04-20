"use client";

import { useState } from "react";
import type { AgentEvent } from "@/components/JobStream";

type AgentState = "waiting" | "active" | "done";

type AgentInfo = {
  key: string;
  italian: string;
  label: string;
};

const AGENTS: AgentInfo[] = [
  { key: "consigliere", italian: "Il Consigliere", label: "Planning" },
  { key: "soldato", italian: "Il Soldato", label: "Scraping" },
  { key: "ghostwriter", italian: "Il Ghostwriter", label: "Writing" },
];

function getAgentState(
  agent: AgentInfo,
  status: string,
  seenAgents: Set<string>
): AgentState {
  const phaseMap: Record<string, string> = {
    consigliere: "planning",
    soldato: "scraping",
    ghostwriter: "writing",
  };
  const phase = phaseMap[agent.key];

  if (status === "done" || status === "failed") return "done";

  // done if a later agent has been seen
  const order = AGENTS.map((a) => a.key);
  const idx = order.indexOf(agent.key);
  const laterActive = order
    .slice(idx + 1)
    .some((k) => seenAgents.has(k));
  if (laterActive) return "done";

  if (status === phase || seenAgents.has(agent.key)) return "active";
  return "waiting";
}

function getLatestMessage(
  agent: string,
  events: AgentEvent[]
): string | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i];
    if (e.agent !== agent) continue;
    if (e.kind === "status") return String(e.payload.msg ?? "");
    if (e.kind === "tool_call") {
      const tool = e.payload.tool as string | undefined;
      const arg = (e.payload.query ?? e.payload.url ?? "") as string;
      return `${tool ?? "?"}(${arg})`;
    }
  }
  return null;
}

type Props = {
  status: string;
  seenAgents: Set<string>;
  events: AgentEvent[];
  ended: boolean;
};

export function AgentLoader({ status, seenAgents, events, ended }: Props) {
  const [wireOpen, setWireOpen] = useState(false);
  const isRunning = !ended && status !== "done" && status !== "failed";

  // Find the currently active agent
  const activeAgent = AGENTS.find(
    (a) => getAgentState(a, status, seenAgents) === "active"
  );

  return (
    <div className="mb-6">
      {/* --- Compact loader bar --- */}
      <div className="border border-goldDim/30 bg-paper/80 overflow-hidden">
        {/* Agent pills row */}
        <div className="flex items-center gap-0 border-b border-goldDim/15">
          {AGENTS.map((agent) => {
            const state = getAgentState(agent, status, seenAgents);
            return (
              <div
                key={agent.key}
                className={`
                  flex-1 px-4 py-3 text-center transition-all duration-500
                  ${state === "active" ? "bg-paperLight" : ""}
                `}
              >
                <p
                  className={`font-display text-[10px] uppercase tracking-[0.25em] transition-colors duration-500
                    ${state === "active" ? "text-goldBright" : state === "done" ? "text-goldDim" : "text-inkDim/40"}
                  `}
                >
                  {agent.italian}
                </p>
                <div className="mt-1 flex items-center justify-center gap-1.5">
                  {/* Status dot */}
                  <span
                    className={`
                      inline-block h-1.5 w-1.5 rounded-full transition-colors duration-500
                      ${state === "active" ? "bg-goldBright animate-pulse" : ""}
                      ${state === "done" ? "bg-goldDim" : ""}
                      ${state === "waiting" ? "bg-inkDim/20" : ""}
                    `}
                  />
                  <span
                    className={`text-xs transition-colors duration-500
                      ${state === "active" ? "text-gold" : state === "done" ? "text-inkDim" : "text-inkDim/30"}
                    `}
                  >
                    {state === "active"
                      ? agent.label
                      : state === "done"
                      ? "Done"
                      : "Waiting"}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Shimmer bar - only visible while running */}
        {isRunning && (
          <div className="h-[2px] w-full overflow-hidden bg-paperLight">
            <div className="agent-shimmer h-full w-1/3 bg-gradient-to-r from-transparent via-gold/60 to-transparent" />
          </div>
        )}

        {/* Active agent message */}
        {activeAgent && isRunning && (
          <div className="px-4 py-2.5 flex items-center gap-2 min-h-[36px]">
            <span className="font-display text-[10px] uppercase tracking-[0.2em] text-goldDim shrink-0">
              [{activeAgent.italian}]
            </span>
            <span className="text-xs text-inkDim truncate">
              {getLatestMessage(activeAgent.key, events) ?? "..."}
            </span>
          </div>
        )}

        {/* Done / failed state */}
        {!isRunning && status === "done" && (
          <div className="px-4 py-2.5">
            <span className="text-xs text-goldDim italic">
              The family has delivered the dossier.
            </span>
          </div>
        )}
        {!isRunning && status === "failed" && (
          <div className="px-4 py-2.5">
            <span className="text-xs text-blood italic">
              The operation has failed.
            </span>
          </div>
        )}
      </div>

      {/* --- Collapsible wire log --- */}
      <button
        onClick={() => setWireOpen((v) => !v)}
        className="mt-1 flex w-full items-center gap-1.5 px-2 py-1.5 text-left group"
      >
        <svg
          className={`h-3 w-3 text-inkDim/40 transition-transform duration-200 group-hover:text-inkDim ${
            wireOpen ? "rotate-90" : ""
          }`}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
        >
          <path d="M4 2l4 4-4 4" />
        </svg>
        <span className="text-[11px] uppercase tracking-[0.2em] text-inkDim/40 group-hover:text-inkDim transition-colors">
          Wire
          {events.length > 0 && (
            <span className="ml-1.5 text-inkDim/30">({events.length})</span>
          )}
        </span>
      </button>

      {wireOpen && (
        <div className="border border-goldDim/15 bg-paper/40 px-4 py-3 max-h-56 overflow-y-auto text-sm leading-relaxed">
          {events.length === 0 && (
            <p className="italic text-inkDim/40 text-xs">
              Waiting for the family to check in...
            </p>
          )}
          {events.map((e, index) => (
            <div key={`${e.id}-${index}`} className="mb-0.5">
              <span className="font-display text-[10px] uppercase text-goldDim/70">
                [{e.agent}]
              </span>{" "}
              <span className="text-xs text-inkDim">
                {formatPayload(e.kind, e.payload)}
              </span>
            </div>
          ))}
          {ended && (
            <p className="mt-2 italic text-goldDim/60 text-xs">
              — end of transmission —
            </p>
          )}
        </div>
      )}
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
