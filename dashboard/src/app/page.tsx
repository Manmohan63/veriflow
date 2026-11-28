"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  CheckCircle2,
  Code2,
  Cpu,
  ExternalLink,
  Shield,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import FlowRunnerBar from "@/components/FlowRunnerBar";
import ReplayFilmstrip from "@/components/ReplayFilmstrip";
import SelfHealingDiffCard from "@/components/SelfHealingDiffCard";
import CodeExportModal from "@/components/CodeExportModal";
import UIStateGraphViewer from "@/components/UIStateGraphViewer";
import { PRESET_FLOWS, type FlowPreset } from "@/lib/presets";
import type {
  BugReportBundle,
  ChaosState,
  GeneratedCode,
  MetricsSummary,
  RegressionImpactReport,
  ReplayStepItem,
  RunDetailResponse,
  RunStatus,
  SavedStepSpec,
  SelectorHealedDiff,
  UIGraphSnapshot,
} from "@/types/veriflow";

const ENGINE_BASE_URL =
  process.env.NEXT_PUBLIC_ENGINE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export default function VeriFlowCommandCenter() {
  const [targetUrl, setTargetUrl] = useState("http://localhost:3000/demo-shop");
  const [flowPrompt, setFlowPrompt] = useState(PRESET_FLOWS[0].flow);
  const [activePresetId, setActivePresetId] = useState<string | null>(PRESET_FLOWS[0].id);

  // Baseline selector capture & replay for live Chaos Shop self-healing
  const [capturedBaselines, setCapturedBaselines] = useState<Record<string, SavedStepSpec[]>>({});
  const [replayBaseline, setReplayBaseline] = useState(false);

  const [chaosState, setChaosState] = useState<ChaosState | null>(null);
  const [engineOnline, setEngineOnline] = useState<boolean | null>(null);
  const [plannerMode, setPlannerMode] = useState<string>("heuristic_fallback");

  // Active Run & SSE Replay State
  const [runId, setRunId] = useState<string | null>(null);
  const [runStatus, setRunStatus] = useState<RunStatus>("idle");
  const [runSummary, setRunSummary] = useState<string>("");
  const [steps, setSteps] = useState<ReplayStepItem[]>([]);
  const [selectedStepIndex, setSelectedStepIndex] = useState<number | null>(null);
  const [healedDiffs, setHealedDiffs] = useState<SelectorHealedDiff[]>([]);
  const [generatedCode, setGeneratedCode] = useState<GeneratedCode | null>(null);
  const [bugReport, setBugReport] = useState<BugReportBundle | null>(null);
  const [isCodeModalOpen, setIsCodeModalOpen] = useState(false);

  // Metrics & UI Knowledge Graph
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);
  const [graph, setGraph] = useState<UIGraphSnapshot | null>(null);
  const [impact, setImpact] = useState<RegressionImpactReport | null>(null);

  // Auto-detect origin for built-in /demo-shop URL
  useEffect(() => {
    if (typeof window !== "undefined") {
      setTargetUrl(`${window.location.origin}/demo-shop`);
    }
  }, []);

  const refreshAuxiliaryData = useCallback(async () => {
    try {
      const [healthResp, metricsResp, graphResp] = await Promise.all([
        fetch(`${ENGINE_BASE_URL}/health`),
        fetch(`${ENGINE_BASE_URL}/api/metrics`),
        fetch(`${ENGINE_BASE_URL}/api/adapters/graph`),
      ]);
      if (healthResp.ok) {
        const h = await healthResp.json();
        setEngineOnline(true);
        setPlannerMode(h.planner_mode || "heuristic_fallback");
      } else {
        setEngineOnline(false);
      }
      if (metricsResp.ok) {
        setMetrics((await metricsResp.json()) as MetricsSummary);
      }
      if (graphResp.ok) {
        setGraph((await graphResp.json()) as UIGraphSnapshot);
      }
    } catch {
      setEngineOnline(false);
    }
  }, []);

  const refreshChaosState = useCallback(async () => {
    try {
      const resp = await fetch("/api/chaos-state", { cache: "no-store" });
      if (resp.ok) {
        setChaosState((await resp.json()) as ChaosState);
      }
    } catch {
      // Ignore local poll failure
    }
  }, []);

  useEffect(() => {
    refreshAuxiliaryData();
    refreshChaosState();
    const interval = setInterval(refreshChaosState, 3000);
    return () => clearInterval(interval);
  }, [refreshAuxiliaryData, refreshChaosState]);

  function handleSelectPreset(preset: FlowPreset) {
    setActivePresetId(preset.id);
    setFlowPrompt(preset.flow);
    if (preset.forceBaselineReplay) {
      setReplayBaseline(true);
    }
  }

  async function handleToggleChaos() {
    const nextEnabled = !chaosState?.enabled;
    const resp = await fetch("/api/chaos-state", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: nextEnabled }),
    });
    if (resp.ok) {
      const updated = (await resp.json()) as ChaosState;
      setChaosState(updated);
      // Automatically arm baseline selector replay when Chaos Mode is turned ON
      // so breaking the DOM live on stage immediately triggers SelfHealer!
      if (updated.enabled) {
        setReplayBaseline(true);
      }
    }
  }

  async function handleAnalyzeImpact(selector: string) {
    try {
      const resp = await fetch(
        `${ENGINE_BASE_URL}/api/adapters/graph/impact?selector=${encodeURIComponent(selector)}`
      );
      if (resp.ok) {
        setImpact((await resp.json()) as RegressionImpactReport);
      }
    } catch {
      // Ignore offline error
    }
  }

  function resolveBaselineStepsForRun(): SavedStepSpec[] | undefined {
    const key = `${targetUrl.trim()}::${flowPrompt.trim()}`;
    if (!replayBaseline) return undefined;
    if (capturedBaselines[key] && capturedBaselines[key].length > 0) {
      return capturedBaselines[key];
    }
    const matchingPreset = PRESET_FLOWS.find(
      (p) => p.id === activePresetId || p.flow === flowPrompt.trim()
    );
    if (matchingPreset && targetUrl.includes("/demo-shop")) {
      return matchingPreset.baselineSteps;
    }
    return undefined;
  }

  async function handleRunFlow() {
    setRunStatus("running");
    setRunSummary("Starting Chromium & connecting to VeriFlow SSE stream...");
    setSteps([]);
    setSelectedStepIndex(null);
    setHealedDiffs([]);
    setGeneratedCode(null);
    setBugReport(null);

    const savedSteps = resolveBaselineStepsForRun();

    try {
      const response = await fetch(`${ENGINE_BASE_URL}/api/runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: targetUrl.trim(),
          flow: flowPrompt.trim(),
          saved_steps: savedSteps,
          timeout_ms: savedSteps ? 1400 : 4000,
          include_dom_in_steps: true,
        }),
      });

      if (!response.ok || !response.body) {
        throw new Error(`Engine returned HTTP ${response.status}`);
      }

      const headerRunId = response.headers.get("x-run-id");
      if (headerRunId) setRunId(headerRunId);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let resolvedRunId = headerRunId || "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          if (!frame.trim()) continue;
          let eventName = "message";
          const dataLines: string[] = [];
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length === 0) continue;
          const payload = JSON.parse(dataLines.join("\n"));

          if (eventName === "run_started") {
            resolvedRunId = payload.run_id;
            setRunId(payload.run_id);
            setRunSummary(`Executing on ${payload.url} (${payload.planner_mode})...`);
          } else if (eventName === "step_started" && payload.action !== "done") {
            const incomingIndex = Number(payload.step_index);
            setSteps((prev) => [
              ...prev.filter((s) => s.step_index !== incomingIndex),
              {
                step_index: incomingIndex,
                action: payload.action,
                status: "running",
                planned_selector: payload.css_selector,
                value: payload.value,
                expected_text: payload.expected_text,
                confidence: payload.confidence ?? 0.85,
                reasoning: payload.reasoning ?? "",
                duration_ms: 0,
                viewport_width: 1280,
                viewport_height: 800,
                healed: false,
                console_errors: [],
                network_errors: [],
              },
            ]);
            setSelectedStepIndex(incomingIndex);
          } else if (eventName === "SELECTOR_HEALED") {
            const diff = payload as SelectorHealedDiff;
            setHealedDiffs((prev) => [...prev, diff]);
          } else if (eventName === "step_completed") {
            const idx = Number(payload.step_index);
            setSteps((prev) =>
              prev.map((s) =>
                s.step_index === idx
                  ? {
                      ...s,
                      status: payload.status,
                      selector_used: payload.selector_used,
                      value: payload.value ?? s.value,
                      expected_text: payload.expected_text ?? s.expected_text,
                      reasoning: payload.reasoning || s.reasoning,
                      confidence: payload.confidence ?? s.confidence,
                      duration_ms: payload.duration_ms ?? 0,
                      screenshot_base64: payload.screenshot_base64 || s.screenshot_base64,
                      screenshot_url: payload.screenshot_url || s.screenshot_url,
                      bounding_box: payload.bounding_box || s.bounding_box,
                      viewport_width: payload.viewport_width || 1280,
                      viewport_height: payload.viewport_height || 800,
                      healed: Boolean(payload.healed),
                      healed_diff: payload.healed_diff || null,
                      console_errors: payload.console_errors || [],
                      network_errors: payload.network_errors || [],
                      error_message: payload.error_message || null,
                    }
                  : s
              )
            );
            setSelectedStepIndex(idx);
          } else if (eventName === "run_completed" || eventName === "run_failed") {
            resolvedRunId = payload.run_id || resolvedRunId;
            setRunStatus(payload.status === "passed" ? "passed" : "failed");
            setRunSummary(payload.summary || payload.error || "");
          }
        }
      }

      // Fetch complete run detail, generated Playwright code, and Jira/GitHub bug report
      if (resolvedRunId) {
        const [detailResp, bugResp] = await Promise.all([
          fetch(`${ENGINE_BASE_URL}/api/runs/${resolvedRunId}`),
          fetch(`${ENGINE_BASE_URL}/api/runs/${resolvedRunId}/bug-report`),
        ]);

        if (detailResp.ok) {
          const detail = (await detailResp.json()) as RunDetailResponse;
          setGeneratedCode(detail.generated_code);
          setHealedDiffs(detail.healed_selectors);
          setRunStatus(detail.status === "passed" ? "passed" : "failed");
          setRunSummary(detail.summary);

          // Lock clean baseline selectors after a successful Clean DOM run so subsequent Chaos runs heal them!
          if (detail.status === "passed" && !chaosState?.enabled && detail.steps.length > 0) {
            const key = `${targetUrl.trim()}::${flowPrompt.trim()}`;
            const extractedBaseline: SavedStepSpec[] = detail.steps
              .filter((st) => st.planned_action.action !== "done")
              .map((st) => ({
                action: st.planned_action.action,
                css_selector: st.selector_used || st.planned_action.css_selector || undefined,
                value: st.planned_action.value || undefined,
                press_enter: st.planned_action.press_enter,
                expected_text: st.planned_action.expected_text || undefined,
                target_role: st.planned_action.target_role || undefined,
                target_text: st.planned_action.target_text || undefined,
                target_aria_label: st.planned_action.target_aria_label || undefined,
                expected_bbox: st.planned_action.expected_bbox || null,
              }));
            setCapturedBaselines((prev) => ({ ...prev, [key]: extractedBaseline }));
          }
        }

        if (bugResp.ok) {
          setBugReport((await bugResp.json()) as BugReportBundle);
        }
      }

      await refreshAuxiliaryData();
    } catch (err) {
      setRunStatus("failed");
      setRunSummary(
        err instanceof Error
          ? `Engine connection error: ${err.message} (Ensure FastAPI engine is running on ${ENGINE_BASE_URL})`
          : "Failed to execute E2E run."
      );
    }
  }

  const currentKey = `${targetUrl.trim()}::${flowPrompt.trim()}`;
  const hasCapturedBaseline = Boolean(capturedBaselines[currentKey]?.length);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Command Center Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-500 text-slate-950 shadow-lg shadow-emerald-500/20">
              <Shield className="h-5 w-5 stroke-[2.5]" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-extrabold tracking-tight text-white">
                  VeriFlow
                </span>
                <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-300">
                  Command Center
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                Autonomous Multimodal Browser QA & Self-Healing E2E Agent
              </p>
            </div>
          </div>

          {/* Engine Telemetry Pills & Quick Actions */}
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
                engineOnline
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : engineOnline === false
                  ? "border-rose-500/35 bg-rose-500/10 text-rose-300"
                  : "border-slate-800 bg-slate-900 text-slate-400"
              }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              {engineOnline
                ? `Engine Online • ${plannerMode}`
                : engineOnline === false
                ? "Engine Offline (:8000)"
                : "Checking Engine..."}
            </span>

            {metrics && (
              <div className="hidden items-center gap-2 rounded-full border border-slate-800 bg-slate-900/90 px-3 py-1 text-xs text-slate-300 md:inline-flex">
                <Activity className="h-3.5 w-3.5 text-cyan-400" />
                <span>Pass: {metrics.pass_rate}%</span>
                <span className="text-slate-600">•</span>
                <span className="text-amber-300">
                  Healed: {metrics.total_selectors_healed}
                </span>
              </div>
            )}

            <Link
              href="/demo-shop"
              target="_blank"
              className="inline-flex items-center gap-1.5 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/20"
            >
              <Sparkles className="h-3.5 w-3.5 text-amber-400" />
              Chaos Shop (/demo-shop)
              <ExternalLink className="h-3 w-3" />
            </Link>

            <button
              type="button"
              onClick={() => setIsCodeModalOpen(true)}
              disabled={!generatedCode}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-cyan-400/50 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Code2 className="h-3.5 w-3.5 text-cyan-400" />
              Export Playwright Code
            </button>
          </div>
        </div>
      </header>

      {/* Main Dashboard Workspace */}
      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {/* 1. Flow Runner Bar */}
        <FlowRunnerBar
          targetUrl={targetUrl}
          onTargetUrlChange={setTargetUrl}
          flowPrompt={flowPrompt}
          onFlowPromptChange={setFlowPrompt}
          activePresetId={activePresetId}
          onSelectPreset={handleSelectPreset}
          replayBaseline={replayBaseline}
          onReplayBaselineChange={setReplayBaseline}
          hasCapturedBaseline={hasCapturedBaseline}
          chaosState={chaosState}
          onToggleChaos={handleToggleChaos}
          isRunning={runStatus === "running"}
          onRunFlow={handleRunFlow}
        />

        {/* Run Summary Banner */}
        {runStatus !== "idle" && (
          <div
            className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs ${
              runStatus === "passed"
                ? "border-emerald-500/40 bg-emerald-950/30 text-emerald-200"
                : runStatus === "failed"
                ? "border-rose-500/40 bg-rose-950/30 text-rose-200"
                : "border-cyan-500/35 bg-cyan-950/25 text-cyan-200"
            }`}
          >
            <div className="flex items-center gap-2.5">
              {runStatus === "passed" && (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              )}
              {runStatus === "failed" && (
                <XCircle className="h-4 w-4 shrink-0 text-rose-400" />
              )}
              {runStatus === "running" && (
                <Wrench className="h-4 w-4 shrink-0 animate-spin text-cyan-400" />
              )}
              <span className="font-semibold">{runSummary}</span>
            </div>
            {runId && (
              <span className="font-mono text-[11px] opacity-80">Run ID: {runId}</span>
            )}
          </div>
        )}

        {/* 2. Live Step-by-Step Replay Filmstrip */}
        <ReplayFilmstrip
          steps={steps}
          selectedStepIndex={selectedStepIndex}
          onSelectStep={setSelectedStepIndex}
          engineBaseUrl={ENGINE_BASE_URL}
          isRunning={runStatus === "running"}
        />

        {/* 3. Self-Healing Diff Card + Export Clean Playwright Code CTA */}
        <SelfHealingDiffCard
          healedDiffs={healedDiffs}
          hasGeneratedCode={Boolean(generatedCode)}
          onOpenCodeModal={() => setIsCodeModalOpen(true)}
        />

        {/* 4. Interactive UI State Knowledge Graph Viewer */}
        <UIStateGraphViewer
          graph={graph}
          impact={impact}
          onRefreshGraph={refreshAuxiliaryData}
          onAnalyzeImpact={handleAnalyzeImpact}
        />
      </main>

      {/* Export Clean Playwright Code Modal */}
      <CodeExportModal
        isOpen={isCodeModalOpen}
        onClose={() => setIsCodeModalOpen(false)}
        runId={runId}
        generatedCode={generatedCode}
        bugReport={bugReport}
      />
    </div>
  );
}
