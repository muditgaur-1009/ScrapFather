"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function ReportViewer({ markdown }: { markdown: string }) {
  return (
    <article className="prose-godfather mt-10 border border-goldDim/40 bg-paper/80 p-8">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>
    </article>
  );
}
