# VeriFlow Autonomous QA Engine (`/engine`)

Production-grade FastAPI backend for **VeriFlow**, an autonomous browser QA and self-healing end-to-end testing agent powered by **Playwright (async Chromium)** and **Gemini 2.5 Flash**.

## Architecture

- `app/browser_runner.py` — Isolated async Chromium runner that navigates to any URL, extracts a clean accessibility outline + interactive DOM map (`role`, `aria-label`, `text`, `bounding_box`, `css_selector`), and records viewport PNG screenshots, console/page errors, network failures, and W3C `.har` archives at every step.
- `app/vision_planner.py` — Multimodal step planner using `GEMINI_API_KEY` (`gemini-2.5-flash`) over the live screenshot + interactive DOM map, outputting structured actions (`click`, `type`, `assert_visible`, `done`) with confidence and reasoning. Automatically falls back to a deterministic multi-clause heuristic selector matcher when `GEMINI_API_KEY` is unset.
- `app/self_healer.py` — Self-healing locator recovery engine. Intercepts `TimeoutError` on broken CSS/ID selectors, re-grounds elements using semantic text similarity + ARIA role/label equivalence + normalized viewport layout similarity, emits `SELECTOR_HEALED` diffs (`old_selector -> new_selector`), and continues test execution seamlessly.
- `app/codegen.py` — Synthesizes runnable Playwright **Python** and **TypeScript** (`@playwright/test`) test scripts using healed selectors.
- `app/store.py` — Thread-safe SQLite persistence store (WAL mode) for run history, step telemetry, and aggregate QA metrics.
- `app/main.py` — FastAPI service exposing `POST /api/runs` (SSE streaming), `GET /api/runs/{id}`, and `GET /api/metrics`.

## Quickstart

```bash
cd engine
python -m pip install -r requirements.txt
python -m playwright install chromium

# Optional: enable multimodal Gemini 2.5 Flash planning
export GEMINI_API_KEY="your-api-key"

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## API Reference

### `POST /api/runs`
Executes an autonomous plain-English user flow (or saved baseline steps) and streams real-time Server-Sent Events (`run_started`, `page_loaded`, `step_started`, `SELECTOR_HEALED`, `step_completed`, `run_completed` / `run_failed`).

```bash
curl -N -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example-store.local",
    "flow": "Search for wireless headphones, add the first result to cart, and verify the cart badge updates to 1"
  }'
```

### `GET /api/runs/{id}`
Returns step screenshots (base64 + PNG URL), `SELECTOR_HEALED` diffs, console/network errors, HAR summary, and generated Playwright Python & TypeScript scripts.

### `GET /api/metrics`
Returns aggregate run pass rates, step counts, self-healing success rates, average confidence, and recent `SELECTOR_HEALED` diffs.

## Pluggable Sponsor-Track Integrations (`app/adapters/`)

1. **Open Agentic Web / MCP Track (`app/adapters/mcp_server.py`)**
   - `POST /mcp` & `GET /mcp`: Model Context Protocol (MCP) JSON-RPC 2.0 server exposing `run_e2e_flow`, `inspect_dom_accessibility`, and `generate_playwright_spec` for external AI coding & QA agents (Claude, Cursor, Antigravity).
2. **Knowledge Graph Track (`app/adapters/ui_graph.py`)**
   - Models discovered application pages, buttons, and `Page -[:TRIGGERS_ACTION]-> Page` transitions. Supports optional `NEO4J_URI` persistence with automatic `networkx`/JSON local graph fallback (`GET /api/adapters/graph`, `POST /api/adapters/graph/transitions`, `GET /api/adapters/graph/impact`).
3. **DevTools / Issue Tracker Track (`app/adapters/bug_reporter.py`)**
   - Generates structured GitHub Issue and Jira REST payloads complete with reproduction steps, failed network status codes, console stack traces, `SELECTOR_HEALED` diffs, and auto-generated Playwright Python/TypeScript regression specs (`GET /api/runs/{id}/bug-report`).

