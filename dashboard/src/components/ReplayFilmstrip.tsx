"use client";

import React, { useState } from "react";
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Clock,
  Crosshair,
  Eye,
  EyeOff,
  Film,
  MousePointerClick,
  ShieldAlert,
  Sparkles,
  Type,
  Wrench,
} from "lucide-react";
import type { ReplayStepItem } from "@/types/veriflow";

interface ReplayFilmstripProps {
  steps: ReplayStepItem[];
  selectedStepIndex: number | null;
  onSelectStep: (stepIndex: number) => void;
  engineBaseUrl: string;
  isRunning: boolean;
}

export default function ReplayFilmstrip({
  steps,
  selectedStepIndex,
  onSelectStep,
  engineBaseUrl,
  isRunning,
}: ReplayFilmstripProps) {
  const [showOverlay, setShowOverlay] = useState(true);

  const activeStep =
    steps.find((s) => s.step_index === selectedStepIndex) ??
    steps[steps.length - 1] ??
    null;

  const resolveScreenshotSrc = (step: ReplayStepItem): string | null => {
    if (step.screenshot_base64) {
      return `data:image/png;base64,${step.screenshot_base64}`;
    }
    if (step.screenshot_url) {
      return `${engineBaseUrl}${step.screenshot_url}`;
    }
    return null;
  };

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
            <Film className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-white">
              Live Step-by-Step Replay Filmstrip
            </h2>
            <p className="text-xs text-slate-400">
              Viewport screenshots with AI action bounding boxes, confidence scores, and console/network health
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowOverlay((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-600 hover:text-white"
        >
          {showOverlay ? (
            <>
              <Eye className="h-3.5 w-3.5 text-emerald-400" />
              Bounding Box Overlay: ON
            </>
          ) : (
            <>
              <EyeOff className="h-3.5 w-3.5 text-slate-400" />
              Bounding Box Overlay: OFF
            </>
          )}
        </button>
      </div>

      {/* Empty State */}
      {steps.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 py-16 text-center">
          <Crosshair className="mb-3 h-9 w-9 text-slate-600" />
          <p className="text-sm font-medium text-slate-300">
            {isRunning
              ? "Launching headless Chromium & capturing initial DOM accessibility tree..."
              : "No replay frames yet — choose a preset flow above and click Run Agent."}
          </p>
          <p className="mt-1 max-w-md text-xs text-slate-500">
            Every step streams live via SSE with viewport screenshots, target bounding boxes, and HAR/console diagnostics.
          </p>
        </div>
      ) : (
        <>
          {/* Horizontal Filmstrip Thumbnails */}
          <div className="mb-4 flex gap-3 overflow-x-auto pb-2">
            {steps.map((step) => {
              const isSelected = activeStep?.step_index === step.step_index;
              const thumbSrc = resolveScreenshotSrc(step);
              const hasErrors =
                step.console_errors.length > 0 || step.network_errors.length > 0;

              return (
                <button
                  key={step.step_index}
                  type="button"
                  onClick={() => onSelectStep(step.step_index)}
                  className={`group relative flex w-48 shrink-0 flex-col overflow-hidden rounded-xl border text-left transition ${
                    isSelected
                      ? "border-cyan-400 bg-slate-900 ring-2 ring-cyan-400/25"
                      : "border-slate-800 bg-slate-950/80 hover:border-slate-700"
                  }`}
                >
                  <div className="relative aspect-[16/10] w-full bg-slate-950">
                    {thumbSrc ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={thumbSrc}
                        alt={`Step ${step.step_index}`}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full items-center justify-center text-[11px] text-slate-500">
                        Executing...
                      </div>
                    )}

                    <span className="absolute left-2 top-2 rounded bg-slate-950/85 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                      #{step.step_index} {step.action.toUpperCase()}
                    </span>

                    {step.healed && (
                      <span className="absolute right-2 top-2 inline-flex items-center gap-0.5 rounded bg-amber-400 px-1.5 py-0.5 text-[10px] font-extrabold text-slate-950">
                        <Wrench className="h-2.5 w-2.5" />
                        HEALED
                      </span>
                    )}
                  </div>

                  <div className="flex items-center justify-between px-2.5 py-2 text-[11px]">
                    <span className="truncate font-mono text-slate-300">
                      {step.selector_used || step.planned_selector || step.action}
                    </span>
                    <span
                      className={`ml-1.5 shrink-0 font-semibold ${
                        hasErrors ? "text-amber-400" : "text-emerald-400"
                      }`}
                    >
                      {Math.round(step.confidence * 100)}%
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Active Step Viewport Stage + Telemetry Sidebar */}
          {activeStep && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              {/* Screenshot Stage with Bounding Box Overlay */}
              <div className="lg:col-span-8">
                <div className="relative aspect-[16/10] w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-950 shadow-inner">
                  {resolveScreenshotSrc(activeStep) ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={resolveScreenshotSrc(activeStep)!}
                      alt={`Replay frame ${activeStep.step_index}`}
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-400">
                      Waiting for step screenshot...
                    </div>
                  )}

                  {/* Precision Percentage Bounding-Box Overlay */}
                  {showOverlay && activeStep.bounding_box && (
                    <div
                      style={{
                        left: `${
                          (activeStep.bounding_box.x /
                            (activeStep.viewport_width || 1280)) *
                          100
                        }%`,
                        top: `${
                          (activeStep.bounding_box.y /
                            (activeStep.viewport_height || 800)) *
                          100
                        }%`,
                        width: `${Math.max(
                          1.5,
                          (activeStep.bounding_box.width /
                            (activeStep.viewport_width || 1280)) *
                            100
                        )}%`,
                        height: `${Math.max(
                          2.2,
                          (activeStep.bounding_box.height /
                            (activeStep.viewport_height || 800)) *
                            100
                        )}%`,
                      }}
                      className={`pointer-events-none absolute rounded-md border-2 transition-all duration-300 ${
                        activeStep.healed
                          ? "border-amber-400 bg-amber-400/20 shadow-[0_0_20px_rgba(251,191,36,0.65)]"
                          : activeStep.action === "type"
                          ? "border-cyan-400 bg-cyan-400/15 shadow-[0_0_18px_rgba(34,211,238,0.55)]"
                          : "border-emerald-400 bg-emerald-400/20 shadow-[0_0_18px_rgba(52,211,153,0.6)]"
                      }`}
                    >
                      {/* Center Target Dot */}
                      <span
                        className={`absolute left-1/2 top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-4 ${
                          activeStep.healed
                            ? "bg-amber-400 ring-amber-400/40"
                            : "bg-emerald-400 ring-emerald-400/40"
                        }`}
                      />
                      {/* Action Callout Pill */}
                      <div
                        className={`absolute -top-7 left-0 whitespace-nowrap rounded-md px-2 py-0.5 font-mono text-[10px] font-bold shadow-lg ${
                          activeStep.healed
                            ? "bg-amber-400 text-slate-950"
                            : "bg-emerald-400 text-slate-950"
                        }`}
                      >
                        {activeStep.action.toUpperCase()}
                        {activeStep.value ? ` "${activeStep.value}"` : ""}
                        {activeStep.expected_text
                          ? ` == "${activeStep.expected_text}"`
                          : ""}
                        {" • "}
                        {Math.round(activeStep.confidence * 100)}%
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Step Metadata, Confidence & Console/Network Health */}
              <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/80 p-4 lg:col-span-4">
                <div className="space-y-3.5">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-300">
                      {activeStep.action === "click" && (
                        <MousePointerClick className="h-4 w-4 text-emerald-400" />
                      )}
                      {activeStep.action === "type" && (
                        <Type className="h-4 w-4 text-cyan-400" />
                      )}
                      {activeStep.action === "assert_visible" && (
                        <Sparkles className="h-4 w-4 text-indigo-400" />
                      )}
                      Step {activeStep.step_index} • {activeStep.action}
                    </span>

                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                        activeStep.status === "healed"
                          ? "bg-amber-500/20 text-amber-300"
                          : activeStep.status === "passed"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : activeStep.status === "failed"
                          ? "bg-rose-500/20 text-rose-300"
                          : "bg-cyan-500/20 text-cyan-300"
                      }`}
                    >
                      {activeStep.status}
                    </span>
                  </div>

                  {/* Confidence Bar */}
                  <div>
                    <div className="mb-1 flex items-center justify-between text-xs">
                      <span className="text-slate-400">Planner Confidence</span>
                      <span className="font-mono font-bold text-emerald-400">
                        {(activeStep.confidence * 100).toFixed(1)}%
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        style={{ width: `${Math.round(activeStep.confidence * 100)}%` }}
                        className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-cyan-400"
                      />
                    </div>
                  </div>

                  {/* Selector & Coordinates */}
                  <div className="rounded-lg border border-slate-800/90 bg-slate-900/70 p-2.5">
                    <div className="text-[11px] font-medium text-slate-400">
                      Resolved Selector
                    </div>
                    <div className="mt-0.5 break-all font-mono text-xs text-cyan-300">
                      {activeStep.selector_used || activeStep.planned_selector || "—"}
                    </div>
                    {activeStep.bounding_box && (
                      <div className="mt-1.5 font-mono text-[10px] text-slate-500">
                        bbox: ({Math.round(activeStep.bounding_box.x)},{" "}
                        {Math.round(activeStep.bounding_box.y)}) •{" "}
                        {Math.round(activeStep.bounding_box.width)}×
                        {Math.round(activeStep.bounding_box.height)}px
                      </div>
                    )}
                  </div>

                  {/* AI Reasoning */}
                  {activeStep.reasoning && (
                    <div>
                      <div className="text-[11px] font-medium text-slate-400">
                        Agent Reasoning
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-300">
                        {activeStep.reasoning}
                      </p>
                    </div>
                  )}

                  {activeStep.error_message && (
                    <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-2.5 font-mono text-[11px] text-rose-300">
                      {activeStep.error_message}
                    </div>
                  )}
                </div>

                {/* Network & Console Health Footer */}
                <div className="mt-4 border-t border-slate-800 pt-3">
                  <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-300">
                    <span className="inline-flex items-center gap-1.5">
                      <Activity className="h-3.5 w-3.5 text-cyan-400" />
                      Network & Console Health
                    </span>
                    <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-400">
                      <Clock className="h-3 w-3" />
                      {Math.round(activeStep.duration_ms)}ms
                    </span>
                  </div>

                  {activeStep.console_errors.length === 0 &&
                  activeStep.network_errors.length === 0 ? (
                    <div className="flex items-center gap-2 rounded-lg border border-emerald-500/25 bg-emerald-950/25 px-3 py-2 text-xs text-emerald-300">
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                      <span>0 Console Errors • 0 Failed Network Requests</span>
                    </div>
                  ) : (
                    <div className="max-h-28 space-y-1.5 overflow-y-auto rounded-lg border border-amber-500/35 bg-amber-950/20 p-2.5 text-[11px]">
                      {activeStep.network_errors.map((net, i) => (
                        <div
                          key={`net-${i}`}
                          className="flex items-start gap-1.5 text-amber-200"
                        >
                          <AlertOctagon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                          <span className="font-mono">
                            {net.method} {net.status ?? "ERR"} — {net.url}
                          </span>
                        </div>
                      ))}
                      {activeStep.console_errors.map((ce, i) => (
                        <div
                          key={`con-${i}`}
                          className="flex items-start gap-1.5 text-amber-200"
                        >
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                          <span className="line-clamp-2 font-mono">{ce.text}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
