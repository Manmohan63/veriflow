"use client";

import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Database,
  GitBranch,
  RefreshCw,
  Search,
  Terminal,
} from "lucide-react";
import type { RegressionImpactReport, UIGraphSnapshot } from "@/types/veriflow";

interface UIStateGraphViewerProps {
  graph: UIGraphSnapshot | null;
  impact: RegressionImpactReport | null;
  onRefreshGraph: () => void;
  onAnalyzeImpact: (selector: string) => void;
}

function shortStateLabel(pageId: string): string {
  if (pageId.includes("#state:")) {
    const [, statePart] = pageId.split("#state:");
    return `state:${statePart}`;
  }
  try {
    const parsed = new URL(pageId);
    return parsed.pathname === "/" ? parsed.host : parsed.pathname;
  } catch {
    return pageId.slice(-28);
  }
}

export default function UIStateGraphViewer({
  graph,
  impact,
  onRefreshGraph,
  onAnalyzeImpact,
}: UIStateGraphViewerProps) {
  const [selectorInput, setSelectorInput] = useState("");
  const [showCypher, setShowCypher] = useState(false);

  const layout = useMemo(() => {
    const pages = graph?.pages ?? [];
    const edges = graph?.edges ?? [];
    const cols = Math.max(2, Math.min(4, pages.length));
    const colSpacing = 250;
    const rowSpacing = 120;

    const positions = new Map<string, { x: number; y: number }>();
    pages.forEach((node, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      positions.set(node.page_id, {
        x: 115 + col * colSpacing,
        y: 65 + row * rowSpacing,
      });
    });

    const totalRows = Math.max(1, Math.ceil(pages.length / cols));
    const width = Math.max(680, cols * colSpacing + 80);
    const height = Math.max(220, totalRows * rowSpacing + 60);

    return { pages, edges, positions, width, height };
  }, [graph]);

  const originSet = new Set(impact?.origin_pages ?? []);
  const downstreamSet = new Set(impact?.downstream_pages ?? []);

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
            <GitBranch className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-white">
                Interactive UI State Knowledge Graph
              </h2>
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                <Database className="h-3 w-3 text-cyan-400" />
                {graph?.backend || "networkx_json"}
              </span>
            </div>
            <p className="text-xs text-slate-400">
              Directed <code className="text-slate-300">Page -[:TRIGGERS_ACTION]-&gt; Page</code>{" "}
              transitions & component blast-radius analysis
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950">
            <input
              type="text"
              value={selectorInput}
              onChange={(e) => setSelectorInput(e.target.value)}
              placeholder="Analyze selector impact (e.g. #btn-add-cart...)"
              className="w-56 bg-transparent px-3 py-1.5 font-mono text-xs text-slate-200 placeholder-slate-500 outline-none"
            />
            <button
              type="button"
              onClick={() => selectorInput.trim() && onAnalyzeImpact(selectorInput.trim())}
              className="inline-flex items-center gap-1 border-l border-slate-800 bg-slate-800/80 px-2.5 py-1.5 text-xs font-semibold text-cyan-300 hover:bg-slate-800"
            >
              <Search className="h-3.5 w-3.5" />
              Impact
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowCypher((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-700"
          >
            <Terminal className="h-3.5 w-3.5 text-indigo-400" />
            {showCypher ? "Hide Cypher" : "Neo4j Cypher"}
          </button>

          <button
            type="button"
            onClick={onRefreshGraph}
            aria-label="Refresh UI State Graph"
            className="rounded-xl border border-slate-800 bg-slate-950 p-2 text-slate-300 hover:border-slate-700 hover:text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {!graph || graph.node_count === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 bg-slate-950/60 py-10 text-center text-xs text-slate-400">
          Run any E2E flow above to automatically populate discovered pages, selectors, and{" "}
          <code>TRIGGERS_ACTION</code> transitions.
        </div>
      ) : (
        <div className="space-y-4">
          {/* Interactive SVG State Graph */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/90 p-3">
            <svg
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              className="h-64 min-w-full"
            >
              <defs>
                <marker
                  id="arrow-trigger"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#38bdf8" />
                </marker>
              </defs>

              {/* Directed Edges */}
              {layout.edges.map((edge, idx) => {
                const srcPos = layout.positions.get(edge.source);
                const dstPos = layout.positions.get(edge.target);
                if (!srcPos || !dstPos) return null;

                const firstTransition = Object.values(edge.transitions || {})[0];
                const selectorLabel = firstTransition?.selector || "TRIGGERS_ACTION";
                const midX = (srcPos.x + dstPos.x) / 2;
                const midY = (srcPos.y + dstPos.y) / 2 - 14;

                return (
                  <g
                    key={`edge-${idx}`}
                    onClick={() => {
                      if (firstTransition?.selector) {
                        setSelectorInput(firstTransition.selector);
                        onAnalyzeImpact(firstTransition.selector);
                      }
                    }}
                    className="cursor-pointer"
                  >
                    <path
                      d={`M ${srcPos.x} ${srcPos.y} Q ${midX} ${midY} ${dstPos.x} ${dstPos.y}`}
                      fill="none"
                      stroke="#38bdf8"
                      strokeOpacity="0.65"
                      strokeWidth="2"
                      markerEnd="url(#arrow-trigger)"
                    />
                    <rect
                      x={midX - 68}
                      y={midY - 10}
                      width="136"
                      height="18"
                      rx="5"
                      fill="#0f172a"
                      stroke="#1e293b"
                    />
                    <text
                      x={midX}
                      y={midY + 2}
                      textAnchor="middle"
                      fill="#94a3b8"
                      fontSize="9.5"
                      fontFamily="monospace"
                    >
                      {selectorLabel.slice(0, 20)}
                    </text>
                  </g>
                );
              })}

              {/* Page Nodes */}
              {layout.pages.map((node) => {
                const pos = layout.positions.get(node.page_id);
                if (!pos) return null;
                const isOrigin = originSet.has(node.page_id);
                const isDownstream = downstreamSet.has(node.page_id);

                const stroke = isOrigin
                  ? "#fbbf24"
                  : isDownstream
                  ? "#fb7185"
                  : "#34d399";
                const fill = isOrigin
                  ? "rgba(245, 158, 11, 0.16)"
                  : isDownstream
                  ? "rgba(244, 63, 94, 0.16)"
                  : "rgba(15, 23, 42, 0.95)";

                return (
                  <g
                    key={node.page_id}
                    onClick={() => {
                      const firstComp = Object.keys(node.components || {})[0];
                      if (firstComp) {
                        setSelectorInput(firstComp);
                        onAnalyzeImpact(firstComp);
                      }
                    }}
                    className="cursor-pointer"
                  >
                    <rect
                      x={pos.x - 92}
                      y={pos.y - 24}
                      width="184"
                      height="48"
                      rx="10"
                      fill={fill}
                      stroke={stroke}
                      strokeWidth="1.8"
                    />
                    <text
                      x={pos.x}
                      y={pos.y - 4}
                      textAnchor="middle"
                      fill="#f8fafc"
                      fontSize="11"
                      fontWeight="700"
                    >
                      {shortStateLabel(node.page_id).slice(0, 24)}
                    </text>
                    <text
                      x={pos.x}
                      y={pos.y + 13}
                      textAnchor="middle"
                      fill="#94a3b8"
                      fontSize="9.5"
                    >
                      {Object.keys(node.components || {}).length} component(s) •{" "}
                      {(node.flows || []).length} flow(s)
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Regression Impact Analysis Report */}
          {impact && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-950/15 p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-bold text-amber-300">
                  <AlertTriangle className="h-4 w-4" />
                  Regression Impact Blast Radius ({impact.risk_level.toUpperCase()})
                </span>
                <span className="font-mono text-[11px] text-slate-400">
                  {impact.downstream_pages.length} downstream state(s) •{" "}
                  {impact.impacted_flows.length} impacted flow(s)
                </span>
              </div>
              <p className="mt-1 text-slate-300">{impact.summary}</p>
              {impact.impacted_flows.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {impact.impacted_flows.map((flow) => (
                    <span
                      key={flow}
                      className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] text-rose-200"
                    >
                      Broken Flow: {flow}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Optional Cypher Export Drawer */}
          {showCypher && graph.cypher_export.length > 0 && (
            <pre className="max-h-40 overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-cyan-300">
              {graph.cypher_export.join("\n")}
            </pre>
          )}
        </div>
      )}
    </section>
  );
}
