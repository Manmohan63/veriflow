# VeriFlow System Architecture

VeriFlow is an autonomous multimodal browser QA and self-healing end-to-end (E2E) testing platform composed of:

- **`/engine` (Python 3.12 + FastAPI + Playwright Async Chromium + Gemini 2.5 Flash)**: Executes plain-English or recorded baseline E2E flows, streams real-time Server-Sent Events (SSE), heals broken CSS/ID selectors at runtime, persists run/HAR/screenshot telemetry, and exposes pluggable ecosystem adapters (`POST /mcp`, UI State Knowledge Graph, and GitHub/Jira Bug Reporter).
- **`/dashboard` (Next.js 14 App Router + TypeScript + Tailwind CSS)**: Hosts both the **VeriFlow Command Center (`/`)** and the **VoltAudio "Chaos Shop" Demo Target (`/demo-shop`)** with live server-synced DOM selector mutation.
- **`/benchmarks` (`eval_healing.py`)**: Reproducible 15-mutation chaos evaluation harness benchmarking Standard Brittle Playwright (`0.0%` pass rate) against VeriFlow (`100.0%` recovery, `246.28 ms` mean heal latency, `0.0%` false-positive rate).

---

## Diagram 1: Multimodal Vision-DOM Grounding & Self-Healing Locator Loop

```mermaid
flowchart TD
    UserFlow["User Flow Prompt or Saved Baseline Steps"] --> Orchestrator["RunOrchestrator (SSE Stream)"]
    Orchestrator --> Browser["BrowserRunner (Async Chromium)"]

    subgraph Observation["Per-Step Multimodal Observation"]
        Browser --> DOMMap["Interactive DOM + ARIA Snapshot (role, aria-label, text, bbox, css_selector)"]
        Browser --> Screenshot["Viewport PNG Screenshot"]
        Browser --> Telemetry["Live Console Errors + Network Status + W3C HAR"]
    end

    DOMMap --> PlannerGate{"GEMINI_API_KEY Set?"}
    Screenshot --> PlannerGate

    PlannerGate -- "Yes" --> Gemini["VisionPlanner (gemini-2.5-flash Multimodal JSON)"]
    PlannerGate -- "No / Fallback" --> Heuristic["HeuristicSelectorPlanner (Clause Parser + Reading-Order Matcher)"]

    Gemini --> Action["PlannedAction (click | type | assert_visible | done)"]
    Heuristic --> Action

    Action --> ExecTry["Execute Playwright Locator (wait_for visible)"]
    ExecTry -- "Resolved Within Timeout" --> StepPass["Step Passed -> Capture Post-Step State"]
    ExecTry -- "PlaywrightTimeoutError" --> Healer["SelfHealer Re-Grounding Engine"]

    subgraph SelfHealing["Multi-Signal Self-Healing Recovery"]
        Healer --> Score["Composite Score = 0.38*Text + 0.28*ARIA_Role + 0.22*Layout_BBox + 0.12*SelectorHints"]
        Score --> Threshold{"Confidence >= 0.40?"}
        Threshold -- "Yes" --> EmitDiff["Emit SSE event: SELECTOR_HEALED (old_selector -> new_selector)"]
        EmitDiff --> RetryExec["Retry Action with Healed Selector"]
        Threshold -- "No" --> FailRun["Fail Step + Generate Bug Report Bundle"]
    end

    RetryExec --> StepPass
    StepPass --> LoopCheck{"Action == done?"}
    LoopCheck -- "No" --> Browser
    LoopCheck -- "Yes" --> Codegen["Playwright Python + TypeScript Codegen (Pre-Patched with Healed Selectors)"]
```

### Multi-Signal Self-Healing Scoring Model

When a saved or planned CSS/ID selector raises `TimeoutError`, `SelfHealer` (`engine/app/self_healer.py`) extracts a fresh DOM + accessibility map from Chromium and scores every action-compatible candidate $c$:

$$
S(c) = 0.38 \cdot S_{\text{text}}(c) + 0.28 \cdot S_{\text{aria}}(c) + 0.22 \cdot S_{\text{layout}}(c) + 0.12 \cdot S_{\text{hints}}(c)
$$

1. **Semantic Text ($S_{\text{text}}$)**: Hybrid token Jaccard overlap + `SequenceMatcher` fuzzy ratio across visible innerText, `placeholder`, `aria-label`, and `name`.
2. **ARIA Role & Accessible Label ($S_{\text{aria}}$)**: Exact ARIA role match (`1.0`) or role-equivalence group match (`0.72`, e.g., `<button>` refactored to `<a role="button">`) combined with accessible label similarity.
3. **Viewport Layout Similarity ($S_{\text{layout}}$)**: Normalized Euclidean center distance in `[0, 1]` viewport coordinates plus bounding-box aspect/area ratio against `expected_bbox`.
4. **Selector Token Hints ($S_{\text{hints}}$)**: CamelCase/kebab/snake tokens parsed from `old_selector` (allowing healing even when only a raw CSS selector string was saved).

Crucially, `assert_visible` steps still verify `expected_text` after locator recovery, guaranteeing a **`0.0%` false-positive assertion rate** when application business logic genuinely fails (e.g., an HTTP 500 checkout failure banner).

---

## Diagram 2: MCP Server & UI State Graph Architecture

```mermaid
flowchart LR
    subgraph ExternalAgents["External AI Coding & QA Agents"]
        Claude["Claude Code / Desktop"]
        Cursor["Cursor IDE"]
        Antigravity["Google Antigravity"]
    end

    subgraph DashboardUI["Next.js 14 Dashboard (:3000)"]
        CmdCenter["VeriFlow Command Center (/)"]
        ChaosShop["VoltAudio Chaos Shop (/demo-shop)"]
    end

    ExternalAgents -- "JSON-RPC 2.0 (POST /mcp)" --> MCPAdapter["MCPServerAdapter (mcp_server.py)"]
    CmdCenter -- "SSE + REST (/api/runs, /api/metrics)" --> FastAPI["FastAPI Core Engine (:8000)"]
    MCPAdapter --> FastAPI

    subgraph MCPTools["Exposed MCP Tools"]
        T1["run_e2e_flow"]
        T2["inspect_dom_accessibility"]
        T3["generate_playwright_spec"]
    end

    MCPAdapter --- MCPTools

    FastAPI --> Runner["BrowserRunner (Headless Chromium)"]
    Runner -- "Navigates & Tests" --> ChaosShop

    FastAPI -- "Completion Observer Hook" --> UIGraph["UIGraphAdapter (ui_graph.py)"]
    FastAPI --> BugAdapter["BugReporterAdapter (bug_reporter.py)"]
    FastAPI --> SQLite[("SQLite WAL Store (veriflow.db)")]

    subgraph KnowledgeGraph["UI State Knowledge Graph"]
        UIGraph -- "NEO4J_URI Set" --> Neo4j[("Neo4j Graph DB (Page -[:TRIGGERS_ACTION]-> Page)")]
        UIGraph -- "Auto Fallback" --> LocalNX[("NetworkX DiGraph (ui_state_graph.json)")]
        UIGraph --> Impact["Regression Impact Analyzer (/api/adapters/graph/impact)"]
    end

    BugAdapter --> Issues["GitHub Issue Markdown + Jira REST Payload (/api/runs/:id/bug-report)"]
```

---

## Component Boundaries & Pluggable Design

| Layer | Module | Responsibility |
| :--- | :--- | :--- |
| **Browser Runtime** | `engine/app/browser_runner.py` | Isolated async Chromium lifecycle, unique selector synthesis, ARIA snapshot extraction, PNG screenshots, console/network listeners, and W3C `.har` capture. |
| **Multimodal Planner** | `engine/app/vision_planner.py` | Closed-loop `gemini-2.5-flash` vision+DOM planner with automatic fallback to deterministic `HeuristicSelectorPlanner`. |
| **Self-Healing Engine** | `engine/app/self_healer.py` | Intercepts `TimeoutError`, scores live DOM candidates, emits `SELECTOR_HEALED` SSE events, and retries seamlessly. |
| **Code Synthesis** | `engine/app/codegen.py` | Generates runnable `@playwright/test` TypeScript and `async_playwright` Python suites annotated with `# SELECTOR_HEALED` comments. |
| **MCP Track Adapter** | `engine/app/adapters/mcp_server.py` | Standards-compliant MCP JSON-RPC 2.0 server (`POST /mcp`) exposing VeriFlow tools to autonomous coding agents. |
| **Graph Track Adapter** | `engine/app/adapters/ui_graph.py` | Models `Page -[:TRIGGERS_ACTION]-> Page` state graphs in Neo4j + NetworkX/JSON and computes downstream broken user flows per selector change. |
| **Issue Track Adapter** | `engine/app/adapters/bug_reporter.py` | Packages reproduction steps, HTTP 4xx/5xx status tables, console stack traces, and Playwright regression code into Jira & GitHub Issue payloads. |
