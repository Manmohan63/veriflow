"use client";

import React from "react";
import Link from "next/link";
import {
  ExternalLink,
  Flame,
  Globe,
  Loader2,
  Lock,
  Play,
  Sparkles,
  Wand2,
} from "lucide-react";
import { PRESET_FLOWS, type FlowPreset } from "@/lib/presets";
import type { ChaosState } from "@/types/veriflow";

interface FlowRunnerBarProps {
  targetUrl: string;
  onTargetUrlChange: (val: string) => void;
  flowPrompt: string;
  onFlowPromptChange: (val: string) => void;
  activePresetId: string | null;
  onSelectPreset: (preset: FlowPreset) => void;
  replayBaseline: boolean;
  onReplayBaselineChange: (val: boolean) => void;
  hasCapturedBaseline: boolean;
  chaosState: ChaosState | null;
  onToggleChaos: () => void;
  isRunning: boolean;
  onRunFlow: () => void;
}

export default function FlowRunnerBar({
  targetUrl,
  onTargetUrlChange,
  flowPrompt,
  onFlowPromptChange,
  activePresetId,
  onSelectPreset,
  replayBaseline,
  onReplayBaselineChange,
  hasCapturedBaseline,
  chaosState,
  onToggleChaos,
  isRunning,
  onRunFlow,
}: FlowRunnerBarProps) {
  const isChaos = Boolean(chaosState?.enabled);

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 shadow-xl backdrop-blur">
      {/* Top Row: URL + Chaos Shop Live Sync */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <label className="mb-1.5 flex items-center justify-between text-xs font-medium text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Globe className="h-3.5 w-3.5 text-cyan-400" />
              Target Application URL
            </span>
            <Link
              href="/demo-shop"
              target="_blank"
              className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300"
            >
              Open /demo-shop
              <ExternalLink className="h-3 w-3" />
            </Link>
          </label>
          <input
            type="url"
            value={targetUrl}
            onChange={(e) => onTargetUrlChange(e.target.value)}
            placeholder="http://localhost:3000/demo-shop"
            disabled={isRunning}
            className="w-full rounded-xl border border-slate-700/80 bg-slate-950/90 px-3.5 py-2.5 font-mono text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-cyan-400"
          />
        </div>

        <div className="lg:col-span-5">
          <label className="mb-1.5 flex items-center justify-between text-xs font-medium text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
              Plain-English E2E Test Flow
            </span>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-slate-300">
              <input
                type="checkbox"
                checked={replayBaseline}
                onChange={(e) => onReplayBaselineChange(e.target.checked)}
                disabled={isRunning}
                className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-800 text-emerald-500"
              />
              <Lock className="h-3 w-3 text-emerald-400" />
              Replay Baseline Selectors
              {hasCapturedBaseline && (
                <span className="rounded bg-emerald-500/15 px-1.5 py-0.2 text-[10px] font-semibold text-emerald-300">
                  LOCKED
                </span>
              )}
            </label>
          </label>
          <input
            type="text"
            value={flowPrompt}
            onChange={(e) => onFlowPromptChange(e.target.value)}
            placeholder="e.g. Search for wireless headphones, add the first result to cart, and verify the cart badge updates to 1"
            disabled={isRunning}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !isRunning) {
                onRunFlow();
              }
            }}
            className="w-full rounded-xl border border-slate-700/80 bg-slate-950/90 px-3.5 py-2.5 text-xs text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-400"
          />
        </div>

        <div className="flex items-end lg:col-span-2">
          <button
            type="button"
            onClick={onRunFlow}
            disabled={isRunning || !targetUrl.trim() || !flowPrompt.trim()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-cyan-500 px-4 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-emerald-500/15 transition hover:from-emerald-400 hover:to-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Running...
              </>
            ) : (
              <>
                <Play className="h-4 w-4 fill-slate-950" />
                Run Agent
              </>
            )}
          </button>
        </div>
      </div>

      {/* Bottom Row: 3 One-Click Preset Flows + Synced Chaos Switch */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-400">One-Click Presets:</span>
          {PRESET_FLOWS.map((preset) => {
            const selected = activePresetId === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                disabled={isRunning}
                onClick={() => onSelectPreset(preset)}
                className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                  selected
                    ? "border-cyan-400/60 bg-cyan-500/15 text-cyan-200"
                    : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700 hover:text-white"
                }`}
              >
                <Wand2 className="h-3.5 w-3.5 text-cyan-400" />
                <span>{preset.title}</span>
                <span className="rounded-md bg-slate-800/90 px-1.5 py-0.5 text-[10px] font-semibold text-slate-400">
                  {preset.badge}
                </span>
              </button>
            );
          })}
        </div>

        {/* Live Synced Chaos Toggle Shortcut */}
        <button
          type="button"
          onClick={onToggleChaos}
          disabled={isRunning}
          className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
            isChaos
              ? "border-amber-400/60 bg-amber-500/15 text-amber-200 shadow-[0_0_16px_rgba(245,158,11,0.2)]"
              : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-amber-500/40"
          }`}
        >
          <Flame className={`h-3.5 w-3.5 ${isChaos ? "text-amber-400 animate-pulse" : "text-slate-400"}`} />
          <span>Chaos Shop DOM: {isChaos ? `BROKEN (#${chaosState?.seed})` : "CLEAN"}</span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] uppercase ${
              isChaos ? "bg-amber-400 text-slate-950 font-bold" : "bg-slate-800 text-slate-400"
            }`}
          >
            {isChaos ? "ON" : "OFF"}
          </span>
        </button>
      </div>
    </section>
  );
}
