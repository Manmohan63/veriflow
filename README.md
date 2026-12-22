# VeriFlow — Autonomous Multimodal Browser QA & Self-Healing E2E Agent

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-SSE_Streaming-009688?logo=fastapi&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Async_Chromium-2EAD33?logo=playwright&logoColor=white)
![Gemini 2.5 Flash](https://img.shields.io/badge/Gemini-2.5_Flash_Multimodal-4285F4?logo=google&logoColor=white)
![Next.js 14](https://img.shields.io/badge/Next.js-14_App_Router-000000?logo=nextdotjs&logoColor=white)
![MCP Ready](https://img.shields.io/badge/MCP-JSON--RPC_2.0-8B5CF6)
![Self-Healing Recovery](https://img.shields.io/badge/Self--Healing_Recovery-100%25_(15%2F15)-10B981)

**VeriFlow** turns plain-English user flows into self-healing end-to-end Playwright browser tests. Powered by **Playwright Async Chromium** and **Gemini 2.5 Flash** (with a zero-key deterministic heuristic fallback), VeriFlow inspects live screenshots + ARIA accessibility trees, recovers broken CSS/ID selectors at runtime without failing CI, models application state transitions in a **UI Knowledge Graph**, and exports clean TypeScript & Python Playwright specs.

---

## 🌐 Open Agentic Web Live Bundle (`agentic_site/`)

VeriFlow also ships a **100% browser-executed Open Agentic Website** (`agentic_site/`) conforming to the [Worldwide Agentic Web MVP Specification](https://github.com/cognizant-ai-labs/agentic-web):
- **Live Open Agentic Website**: `https://manmohan63.github.io/veriflow/`
- **Published Agent Network URL**: `https://manmohan63.github.io/veriflow/veriflow_qa_network`
- **Multi-Agent Browser Network (`veriflow_qa_network.network.json`)**:
  - `veriflow_concierge` (front agent for Chaos Shop catalog inspection & sandbox cart controls)
  - `self_healing_qa_specialist` (specialist agent for live DOM selector chaos mutation, ARIA/bbox self-healing locator audits, and visitor-confirmed Playwright regression suite receipts)
- **Zero-Server BYOK Privacy & Inter-Site Bridge**: Runs directly in the visitor's browser on their chosen LLM provider/key (Otari, OpenRouter, OpenAI, Gemini, Anthropic) and exposes a cross-origin read bridge (`bridge/action-bridge.html`) so partner Open Agentic Websites can query VeriFlow's QA catalog and selector benchmarks.

---

## Highlights

- **Multimodal Vision + Accessibility Planning (`engine/app/vision_planner.py`)**: Grounds plain-English flows (*"Search for wireless headphones, add the first result to cart, and verify the cart badge updates to 1"*) over live viewport screenshots and extracted ARIA/DOM maps (`role`, `aria-label`, `text`, `bounding_box`, `css_selector`), falling back deterministically when `GEMINI_API_KEY` is unset.
- **Runtime Self-Healing Locator Recovery (`engine/app/self_healer.py`)**: Intercepts `TimeoutError` on stale selectors, re-grounds elements using semantic text + ARIA role equivalence + viewport bounding-box similarity, streams `SELECTOR_HEALED` SSE diffs, and exports pre-healed `@playwright/test` & `async_playwright` suites.
- **Command Center & Built-In "Chaos Shop" (`dashboard/`)**: Next.js 14 workspace featuring a live bounding-box replay filmstrip, self-healing diff cards, interactive SVG state graph viewer, and `/demo-shop` with a **"Break UI Selectors (Chaos Toggle)"** switch to break and heal the DOM live on stage.
- **Pluggable Ecosystem Adapters (`engine/app/adapters/`)**:
  - **MCP Server (`POST /mcp`)**: Exposes `run_e2e_flow`, `inspect_dom_accessibility`, and `generate_playwright_spec` to Claude, Cursor, and Antigravity.
  - **UI State Knowledge Graph (`ui_graph.py`)**: Models `Page -[:TRIGGERS_ACTION]-> Page` transitions in Neo4j with automatic `networkx`/JSON fallback for downstream blast-radius analysis.
  - **Issue Tracker Reporter (`bug_reporter.py`)**: Generates ready-to-file GitHub Issue & Jira payloads with reproduction steps, HTTP 4xx/5xx status tables, console stack traces, and Playwright regression code.

---

## Architecture Overview

```mermaid
flowchart LR
    Agent["AI Agents (MCP POST /mcp)"] --> API["FastAPI Engine (:8000)"]
    UI["Next.js 14 Command Center (:3000)"] -- "SSE /api/runs" --> API

    API --> Planner["VisionPlanner (Gemini 2.5 Flash / Heuristic)"]
    API --> Runner["BrowserRunner (Async Chromium + HAR/Console)"]
    Runner <--> Shop["Target Web App / Chaos Shop (/demo-shop)"]

    Runner -- "TimeoutError" --> Healer["SelfHealer (Text + ARIA + Layout BBox)"]
    Healer -- "SELECTOR_HEALED" --> Runner

    API --> Codegen["Playwright TS & Python Codegen"]
    API --> Graph["UI State Graph (Neo4j / NetworkX)"]
    API --> Bug["GitHub & Jira Bug Reporter"]
```

> Deep-dive architecture diagrams and scoring formulas: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

---

## Quickstart

### Option A: Docker Compose (One Command)

```bash
# Optional: enable multimodal Gemini 2.5 Flash planning
export GEMINI_API_KEY="your-gemini-api-key"

docker compose up --build
```

- **VeriFlow Command Center**: `http://localhost:3000`
- **Built-In Chaos Shop Target**: `http://localhost:3000/demo-shop`
- **FastAPI Engine & OpenAPI Docs**: `http://localhost:8000/docs`
- **MCP JSON-RPC Endpoint**: `http://localhost:8000/mcp`

### Option B: Local Development

```bash
# 1. Start the Python FastAPI Engine (:8000)
cd engine
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# 2. In a second terminal, start the Next.js 14 Dashboard (:3000)
cd dashboard
npm install
npm run dev
```

---

## MCP Client Configuration (Claude Code / Cursor / Antigravity)

Add VeriFlow's `POST /mcp` server to your agent's `mcpServers` configuration so your AI coding assistant can inspect live DOM accessibility trees, run self-healing E2E verification, and generate Playwright regression specs autonomously:

```json
{
  "mcpServers": {
    "veriflow-qa": {
      "type": "http",
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

Example direct JSON-RPC 2.0 call:

```bash
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
      "name": "run_e2e_flow",
      "arguments": {
        "url": "http://localhost:3000/demo-shop",
        "flow": "Search for wireless headphones, add the first result to cart, and verify the cart badge updates to 1"
      }
    }
  }'
```

---

## Empirical Self-Healing Benchmark (`benchmarks/eval_healing.py`)

Evaluated across **45 live headless Chromium runs** spanning **15 simulated `/demo-shop` DOM & API chaos mutations** (renamed/stripped IDs, relocated header/dock buttons, 3x nested class refactors, `<button>`-to-`<a role="button">` migrations, 150px promo banner layout shifts, decoy cookie consent dialogs, and injected HTTP 500 API errors) plus **15 adversarial broken-state probes**:

```bash
python benchmarks/eval_healing.py
```

| Metric | Standard Brittle Playwright | VeriFlow Self-Healing Agent | Improvement / Telemetry |
| :--- | :---: | :---: | :--- |
| **Pass / Recovery Rate (15 Mutations)** | `0.0%` (0/15) | **`100.0%` (15/15)** | `+100.0 percentage points` |
| **Total Broken Selectors Healed** | `0` | **`75`** | Semantic text + ARIA role + layout re-grounding |
| **Mean Healing Latency (ms)** | `N/A (TimeoutError)` | **`246.28 ms`** | P95 healing latency: `735.62 ms` |
| **False-Positive Assertion Rate** | `0.0%` (0/15) | **`0.0%` (0/15)** | Verified against 15 broken-state adversarial probes |
| **Injected 500 API Errors Captured** | `0/3` (aborted on step 1) | **`3/3` (`100.0%`)** | Full HTTP 500 + `console.error` telemetry logged |

Full per-mutation table (`M01`–`M15`): **[benchmarks/results/latest_benchmark.md](benchmarks/results/latest_benchmark.md)**

---

## Repository Structure

```text
veriflow/
├── engine/                       # FastAPI + Playwright Async Chromium + Gemini 2.5 Flash service
│   ├── app/
│   │   ├── browser_runner.py     # Async Chromium DOM/ARIA extractor, screenshots & HAR/console hooks
│   │   ├── vision_planner.py     # Gemini 2.5 Flash multimodal planner + deterministic fallback
│   │   ├── self_healer.py        # Multi-signal TimeoutError locator recovery (SELECTOR_HEALED)
│   │   ├── orchestrator.py       # Real-time SSE test execution pipeline
│   │   ├── codegen.py            # Playwright Python & TypeScript spec generator
│   │   ├── store.py              # SQLite WAL run & metrics repository
│   │   ├── main.py               # POST /api/runs (SSE), GET /api/runs/:id, GET /api/metrics
│   │   └── adapters/             # Pluggable ecosystem integrations
│   │       ├── mcp_server.py     # POST /mcp Model Context Protocol JSON-RPC 2.0 server
│   │       ├── ui_graph.py       # Neo4j + NetworkX Page -[:TRIGGERS_ACTION]-> Page graph
│   │       └── bug_reporter.py   # Structured GitHub Issue & Jira markdown/REST generator
│   └── tests/                    # Pytest unit + live Chromium E2E & adapter test suites
├── dashboard/                    # Next.js 14 (App Router, TypeScript, Tailwind, Lucide)
│   └── src/
│       ├── app/page.tsx          # VeriFlow Command Center (/)
│       ├── app/demo-shop/        # Built-in VoltAudio "Chaos Shop" target (/demo-shop)
│       └── components/           # FlowRunnerBar, ReplayFilmstrip, SelfHealingDiffCard, UIStateGraphViewer
├── benchmarks/
│   ├── eval_healing.py           # 15-mutation Brittle Playwright vs VeriFlow evaluation harness
│   └── results/                  # Saved Markdown & JSON benchmark artifacts
├── docs/
│   └── ARCHITECTURE.md           # System design & Mermaid architecture diagrams
└── docker-compose.yml            # Multi-container orchestration for engine (:8000) + dashboard (:3000)
```

---

## Running Tests

```bash
# Engine unit + live Chromium E2E + MCP/Graph/BugReporter adapter suite
cd engine && python -m pytest -v

# Dashboard TypeScript & production Next.js build verification
cd dashboard && npm run typecheck && npm run build
```
