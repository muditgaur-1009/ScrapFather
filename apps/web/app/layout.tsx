import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ScrapFather — The Don of Deep Research",
  description:
    "A family of AI agents that researches any topic across the open web. Godfather-themed, local-first, open-source.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body
        className="min-h-screen bg-bg text-ink font-serif"
        suppressHydrationWarning
      >
        {children}
      </body>
    </html>
  );
}
