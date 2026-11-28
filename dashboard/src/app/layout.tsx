import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "VeriFlow — Autonomous Browser QA & Self-Healing Command Center",
  description:
    "Multimodal autonomous E2E testing agent with real-time selector self-healing, replay filmstrip, and UI state knowledge graph.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-slate-950 text-slate-100">{children}</body>
    </html>
  );
}
