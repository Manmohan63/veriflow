"use client";

import React, { useState } from "react";
import { Bug, Check, Code2, Copy, Download, X } from "lucide-react";
import type { BugReportBundle, GeneratedCode } from "@/types/veriflow";

interface CodeExportModalProps {
  isOpen: boolean;
  onClose: () => void;
  runId: string | null;
  generatedCode: GeneratedCode | null;
  bugReport: BugReportBundle | null;
}

export default function CodeExportModal({
  isOpen,
  onClose,
  runId,
  generatedCode,
  bugReport,
}: CodeExportModalProps) {
  const [activeTab, setActiveTab] = useState<"typescript" | "python" | "bug_report">(
    "typescript"
  );
  const [copied, setCopied] = useState(false);

  if (!isOpen || !generatedCode) return null;

  const activeContent =
    activeTab === "typescript"
      ? generatedCode.typescript
      : activeTab === "python"
      ? generatedCode.python
      : bugReport?.github_issue.body ||
        "# Bug report markdown loads automatically upon run completion.";

  const filename =
    activeTab === "typescript"
      ? `${runId || "veriflow"}.spec.ts`
      : activeTab === "python"
      ? `test_${runId || "veriflow"}.py`
      : `${runId || "veriflow"}-issue.md`;

  async function handleCopy() {
    await navigator.clipboard.writeText(activeContent);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  function handleDownload() {
    const blob = new Blob([activeContent], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-700/80 bg-slate-900 shadow-2xl">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Code2 className="h-5 w-5 text-cyan-400" />
            <div>
              <h3 className="text-base font-bold text-white">
                Export Self-Healed Playwright Suite & Issue Payload
              </h3>
              <p className="text-xs text-slate-400">
                Ready for CI/CD — broken selectors are automatically replaced with healed locators
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close code export modal"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Language & Issue Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-950/50 px-6 py-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("typescript")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === "typescript"
                  ? "bg-cyan-500/20 text-cyan-200 ring-1 ring-cyan-400/50"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              Playwright TypeScript (.spec.ts)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("python")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === "python"
                  ? "bg-indigo-500/20 text-indigo-200 ring-1 ring-indigo-400/50"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              Playwright Python (.py)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("bug_report")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === "bug_report"
                  ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/50"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Bug className="h-3.5 w-3.5" />
              GitHub / Jira Issue Markdown
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-700"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  Copied!
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy
                </>
              )}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400"
            >
              <Download className="h-3.5 w-3.5" />
              Download {filename}
            </button>
          </div>
        </div>

        {/* Code Body */}
        <div className="flex-1 overflow-auto bg-slate-950 p-5">
          <pre className="font-mono text-xs leading-relaxed text-slate-200">
            {activeContent.split("\n").map((line, i) => {
              const isHealedComment = line.includes("SELECTOR_HEALED");
              return (
                <div
                  key={i}
                  className={
                    isHealedComment
                      ? "-mx-2 rounded bg-amber-500/15 px-2 py-0.5 font-semibold text-amber-300"
                      : ""
                  }
                >
                  {line || " "}
                </div>
              );
            })}
          </pre>
        </div>
      </div>
    </div>
  );
}
