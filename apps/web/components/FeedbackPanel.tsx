"use client";

import { useState } from "react";
import { submitFeedback } from "@/lib/api";

type Props = {
  jobId: string;
  /** Section titles extracted from the report so the user can rate per-section */
  sectionTitles?: string[];
};

export function FeedbackPanel({ jobId, sectionTitles = [] }: Props) {
  const [overall, setOverall] = useState<number | null>(null);
  const [sectionRatings, setSectionRatings] = useState<Record<string, number>>({});
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "submitting" | "done" | "error">("idle");
  const [open, setOpen] = useState(false);

  async function handleSubmit() {
    if (!overall || state !== "idle") return;
    setState("submitting");
    try {
      await submitFeedback(jobId, {
        overall_rating: overall,
        section_ratings: Object.keys(sectionRatings).length ? sectionRatings : undefined,
        comment: comment.trim() || undefined,
      });
      setState("done");
    } catch {
      setState("error");
    }
  }

  if (state === "done") {
    return (
      <div className="mt-8 border border-goldDim/40 bg-paper/80 p-5 text-center">
        <p className="font-display text-sm uppercase tracking-[0.25em] text-gold">
          The Don thanks you.
        </p>
        <p className="mt-1 text-xs text-inkDim">
          Your feedback will improve future research runs.
        </p>
      </div>
    );
  }

  return (
    <div className="mt-8">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 group"
      >
        <svg
          className={`h-3 w-3 text-goldDim transition-transform duration-200 group-hover:text-gold ${open ? "rotate-90" : ""}`}
          viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5"
        >
          <path d="M4 2l4 4-4 4" />
        </svg>
        <span className="font-display text-xs uppercase tracking-[0.25em] text-goldDim group-hover:text-gold transition-colors">
          Rate this dossier
        </span>
      </button>

      {open && (
        <div className="mt-3 border border-goldDim/30 bg-paper/80 p-5">
          {/* Overall stars */}
          <p className="mb-3 font-display text-xs uppercase tracking-[0.2em] text-goldDim">
            Overall quality
          </p>
          <div className="flex gap-2">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                onClick={() => setOverall(n)}
                className={`
                  h-8 w-8 border font-display text-sm transition-all duration-150
                  ${overall !== null && n <= overall
                    ? "border-gold bg-goldDim/20 text-goldBright"
                    : "border-goldDim/30 text-inkDim/50 hover:border-goldDim hover:text-inkDim"}
                `}
              >
                {n}
              </button>
            ))}
            {overall && (
              <span className="ml-2 self-center text-xs text-inkDim">
                {["", "Poor", "Fair", "Good", "Great", "Perfect"][overall]}
              </span>
            )}
          </div>

          {/* Per-section ratings (if sections are available) */}
          {sectionTitles.length > 0 && (
            <div className="mt-5">
              <p className="mb-3 font-display text-xs uppercase tracking-[0.2em] text-goldDim">
                Section ratings (optional)
              </p>
              <div className="space-y-2">
                {sectionTitles.slice(0, 6).map((title) => (
                  <div key={title} className="flex items-center justify-between gap-4">
                    <span className="flex-1 text-xs text-inkDim truncate">{title}</span>
                    <div className="flex gap-1">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button
                          key={n}
                          onClick={() =>
                            setSectionRatings((prev) => ({ ...prev, [title]: n }))
                          }
                          className={`
                            h-6 w-6 border text-[10px] transition-all
                            ${(sectionRatings[title] ?? 0) >= n
                              ? "border-goldDim/60 bg-goldDim/15 text-gold"
                              : "border-goldDim/20 text-inkDim/40 hover:border-goldDim/50"}
                          `}
                        >
                          {n}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Comment */}
          <div className="mt-5">
            <label className="mb-1.5 block font-display text-xs uppercase tracking-[0.2em] text-goldDim">
              Comment (optional)
            </label>
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              rows={2}
              maxLength={1000}
              placeholder="What was missing? What was excellent?"
              className="w-full border border-goldDim/30 bg-bg px-3 py-2 text-sm text-ink placeholder:text-inkDim/40 focus:border-goldDim focus:outline-none resize-none"
            />
          </div>

          <button
            onClick={handleSubmit}
            disabled={!overall || state === "submitting"}
            className="mt-4 w-full border border-gold bg-paperLight py-2 font-display text-xs uppercase tracking-[0.3em] text-gold transition-colors hover:bg-gold hover:text-bg disabled:cursor-not-allowed disabled:opacity-40"
          >
            {state === "submitting" ? "Submitting..." : "Submit to the Don"}
          </button>

          {state === "error" && (
            <p className="mt-2 text-xs text-blood">Failed to submit. Try again.</p>
          )}
        </div>
      )}
    </div>
  );
}
