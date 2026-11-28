"use client";

import React from "react";
import { ArrowRight, Code2, ShieldCheck, Sparkles, Wrench } from "lucide-react";
import type { SelectorHealedDiff } from "@/types/veriflow";

interface SelfHealingDiffCardProps {
  healedDiffs: SelectorHealedDiff[];
  hasGeneratedCode: boolean;
  onOpenCodeModal: () => void;
}

export default function SelfHealingDiffCard({
  healedDiffs,
  hasGeneratedCode,
  onOpenCodeModal,
}: SelfHealingDiffCardProps) {
  return (
    <section className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div
            className={`flex h-8 w-8 items-center justify-center rounded-lg ${
              healedDiffs.length > 0
                ? "bg-amber-500/20 text-amber-400"
                : "bg-emerald-500/15 text-emerald-400"
            }`}
          >
            <Wrench className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-white">
                Self-Healing Locator Recovery
              </h2>
              {healedDiffs.length > 0 && (
                <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[11px] font-bold text-amber-300">
                  {healedDiffs.length} HEALED AT RUNTIME
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              Automatic TimeoutError recovery via semantic text, ARIA role, and viewport layout similarity
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onOpenCodeModal}
          disabled={!hasGeneratedCode}
          className="inline-flex items-center gap-2 rounded-xl border border-cyan-400/50 bg-cyan-500/15 px-3.5 py-2 text-xs font-bold text-cyan-200 transition hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Code2 className="h-4 w-4 text-cyan-300" />
          Export Clean Playwright Code
        </button>
      </div>

      {healedDiffs.length === 0 ? (
        <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/60 px-4 py-5">
          <div className="flex items-center gap-3">
            <ShieldCheck className="h-6 w-6 text-emerald-400" />
            <div>
              <p className="text-xs font-semibold text-slate-200">
                All selectors matched cleanly — 0 locator failures
              </p>
              <p className="mt-0.5 text-xs text-slate-400">
                Toggle &quot;Chaos Shop DOM: ON&quot; above and run again to watch broken button IDs heal live!
              </p>
            </div>
          </div>
          <Sparkles className="h-5 w-5 text-slate-600" />
        </div>
      ) : (
        <div className="space-y-3">
          {healedDiffs.map((diff, idx) => (
            <div
              key={`${diff.step_index}-${idx}`}
              className="rounded-xl border border-amber-500/35 bg-gradient-to-br from-amber-950/25 via-slate-950/90 to-slate-950 p-4"
            >
              <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-amber-400 px-2 py-0.5 font-mono text-[10px] font-extrabold text-slate-950">
                    SELECTOR_HEALED • STEP #{diff.step_index}
                  </span>
                  <span className="text-xs font-medium text-slate-300">
                    Action: <code className="text-amber-200">{diff.action}</code>
                  </span>
                </div>
                <span className="font-mono text-xs font-bold text-emerald-400">
                  {(diff.confidence * 100).toFixed(1)}% Match Confidence
                </span>
              </div>

              {/* Diff Line: old_selector -> new_selector */}
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs">
                <span className="rounded bg-rose-500/15 px-2 py-1 text-rose-300 line-through">
                  - {diff.old_selector}
                </span>
                <ArrowRight className="h-4 w-4 shrink-0 text-slate-500" />
                <span className="rounded bg-emerald-500/15 px-2 py-1 font-semibold text-emerald-300">
                  + {diff.new_selector}
                </span>
                {diff.matched_element?.text && (
                  <span className="ml-auto text-[11px] text-slate-400">
                    label: &quot;{diff.matched_element.text}&quot; ({diff.matched_element.role})
                  </span>
                )}
              </div>

              {/* Multi-signal similarity breakdown */}
              {diff.score_breakdown && Object.keys(diff.score_breakdown).length > 0 && (
                <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {Object.entries(diff.score_breakdown).map(([metric, val]) => (
                    <div
                      key={metric}
                      className="rounded-lg border border-slate-800/80 bg-slate-900/60 px-2.5 py-1.5"
                    >
                      <div className="flex items-center justify-between text-[10px] text-slate-400">
                        <span className="capitalize">{metric.replace("_", " ")}</span>
                        <span className="font-mono font-semibold text-slate-200">
                          {Math.round(val * 100)}%
                        </span>
                      </div>
                      <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          style={{ width: `${Math.round(val * 100)}%` }}
                          className="h-full bg-amber-400"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
