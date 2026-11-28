# VeriFlow Dashboard & Chaos Shop (`/dashboard`)

Next.js 14 (App Router, TypeScript, Tailwind CSS, Lucide Icons) frontend containing both the **VeriFlow Command Center (`/`)** and the built-in **Chaos Shop Demo Target (`/demo-shop`)**.

## Routes

1. **`/` — VeriFlow Command Center**
   - **Flow Runner Bar**: Target URL, plain-English flow input, 3 one-click preset flows, baseline selector replay lock, and live-synced Chaos Shop DOM toggle.
   - **Live Step-by-Step Replay Filmstrip**: Streams step screenshots over SSE with percentage-mapped bounding-box overlays, AI confidence meters, reasoning, and console/network error diagnostics.
   - **Self-Healing Diff Card**: Highlights every `SELECTOR_HEALED` runtime recovery (`- old_selector` → `+ new_selector`) with multi-signal confidence breakdown and a one-click **Export Clean Playwright Code** modal (TypeScript, Python, and GitHub/Jira Issue Markdown).
   - **Interactive UI State Graph Viewer**: Renders discovered `Page -[:TRIGGERS_ACTION]-> Page` transitions with interactive component regression blast-radius analysis and Neo4j Cypher export.

2. **`/demo-shop` — VoltAudio "Chaos Shop" Target**
   - Full interactive audio e-commerce storefront with live search, cart badge updates, and instant checkout confirmation.
   - Includes a server-synced **"Break UI Selectors (Chaos Toggle)"** switch at the top that randomizes element IDs, shifts CSS classes, and renames `"Add to Cart"` → `"Buy Now"` and `"Checkout"` → `"Complete Purchase"` so VeriFlow's self-healing agent can recover live on stage.

## Quickstart

```bash
# Terminal 1: Start VeriFlow FastAPI Engine (:8000)
cd engine
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Start Next.js 14 Dashboard (:3000)
cd dashboard
npm install
npm run dev
```
