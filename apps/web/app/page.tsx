"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { createJob } from "@/lib/api";
import { detectInputType } from "@/lib/detect";

export default function LandingPage() {
  const router = useRouter();
  const [topic, setTopic] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inputType = topic.trim() ? detectInputType(topic) : null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!topic.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const job = await createJob(topic.trim());
      router.push(`/job/${job.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col items-center justify-center px-6 py-20">
      <div className="mb-10 text-center">
        <h1 className="font-display text-5xl font-bold tracking-widest text-gold md:text-6xl animate-flicker">
          ScrapFather
        </h1>
        <p className="mt-3 font-display text-xs uppercase tracking-[0.4em] text-goldDim">
          The Don of Deep Research
        </p>
      </div>

      <div className="gold-divider my-4 w-full max-w-xl" />

      <p className="mt-6 max-w-xl text-center text-lg italic text-inkDim">
        &ldquo;I&rsquo;m gonna make him a research he can&rsquo;t refuse.&rdquo;
      </p>

      <p className="mt-8 max-w-xl text-center text-ink">
        Name a topic — or paste a URL. The family will fan out across the
        open web, read the sources, and bring you back a cited dossier.
      </p>

      <form onSubmit={handleSubmit} className="mt-10 w-full max-w-xl">
        <div className="mb-2 flex items-center justify-between">
          <label
            htmlFor="topic"
            className="font-display text-xs uppercase tracking-widest text-goldDim"
          >
            {inputType === "url"
              ? "URL detected — will analyse directly"
              : "Speak. What do you want to know?"}
          </label>

          {/* Input type badge — appears as soon as we can detect */}
          {inputType && (
            <span
              className={`
                font-display text-[10px] uppercase tracking-[0.25em] px-2 py-0.5 border
                transition-all duration-300
                ${inputType === "url"
                  ? "border-goldDim/60 text-goldBright bg-paperLight"
                  : "border-goldDim/30 text-inkDim"}
              `}
            >
              {inputType === "url" ? "🔗 URL" : "🔍 Query"}
            </span>
          )}
        </div>

        <input
          id="topic"
          type="text"
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="espresso machine history  —or—  https://example.com/article"
          disabled={busy}
          className={`
            w-full border bg-paper px-4 py-3 text-lg text-ink
            placeholder:text-inkDim/40 focus:outline-none transition-colors duration-300
            ${inputType === "url"
              ? "border-gold/70 focus:border-goldBright focus:shadow-gold"
              : "border-goldDim/50 focus:border-gold"}
          `}
        />

        {/* Hint line below input */}
        {inputType === "url" && (
          <p className="mt-1.5 text-xs text-inkDim/60">
            The family will scrape this URL first, then research the surrounding context.
          </p>
        )}

        <button
          type="submit"
          disabled={busy || !topic.trim()}
          className="mt-5 w-full border border-gold bg-paperLight py-3 font-display uppercase tracking-[0.3em] text-gold transition-colors hover:bg-gold hover:text-bg disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy
            ? "Sending the soldiers..."
            : inputType === "url"
            ? "Analyse this URL"
            : "Send the soldiers"}
        </button>
      </form>

      {error && (
        <p className="mt-6 text-sm text-blood">
          <strong>The family is unavailable:</strong> {error}
        </p>
      )}

      <footer className="mt-20 text-center text-xs text-inkDim/60">
        All scraping runs locally. No API keys, no telemetry, no favors owed.
      </footer>
    </main>
  );
}
