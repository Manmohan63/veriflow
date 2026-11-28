"""Full E2E integration tests exercising FastAPI SSE, Playwright Chromium, SelfHealer, HAR/errors, and Codegen."""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.main import create_app

MOCK_STORE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>VeriFlow Demo Store</title>
  <style>
    body { font-family: system-ui, sans-serif; margin: 0; padding: 24px; }
    header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 24px; }
    #catalog-search { width: 380px; padding: 10px 14px; font-size: 15px; }
    .cart-pill { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; }
    .badge { background: #111827; color: #fff; padding: 4px 10px; border-radius: 999px; }
    .grid { display: grid; grid-template-columns: repeat(2, 300px); gap: 16px; }
    .card { border: 1px solid #d1d5db; border-radius: 8px; padding: 16px; }
    .cta { margin-top: 12px; padding: 8px 14px; cursor: pointer; }
  </style>
</head>
<body>
  <header role="banner">
    <input
      data-testid="store-search-input"
      type="search"
      aria-label="Search products"
      placeholder="Search for electronics..."
    />
    <div class="cart-pill">
      <span>Cart</span>
      <span data-testid="cart-badge" role="status" aria-label="Cart badge">0</span>
    </div>
  </header>

  <main role="main">
    <div id="product-list" class="grid">
      <div class="card" data-category="speakers">
        <h3>Portable Bluetooth Speaker</h3>
        <button class="cta" data-testid="add-speaker" aria-label="Add Speaker to cart">Add to Cart</button>
      </div>
      <div class="card" data-category="wireless headphones">
        <h3>AeroNC Wireless Headphones</h3>
        <button class="cta" data-testid="add-headphones-1" aria-label="Add AeroNC Wireless Headphones to cart">Add to Cart</button>
      </div>
      <div class="card" data-category="wireless headphones">
        <h3>StudioPro Wireless Headphones</h3>
        <button class="cta" data-testid="add-headphones-2" aria-label="Add StudioPro Wireless Headphones to cart">Add to Cart</button>
      </div>
    </div>
  </main>

  <script>
    const searchBox = document.querySelector('[data-testid="store-search-input"]');
    const cards = Array.from(document.querySelectorAll('.card'));
    const badge = document.querySelector('[data-testid="cart-badge"]');
    let cartCount = 0;

    function filterProducts() {
      const q = searchBox.value.trim().toLowerCase();
      cards.forEach((card) => {
        const text = (card.innerText + ' ' + (card.dataset.category || '')).toLowerCase();
        card.style.display = (!q || text.includes(q)) ? 'block' : 'none';
      });
    }

    searchBox.addEventListener('input', filterProducts);

    document.querySelectorAll('.cta').forEach((btn) => {
      btn.addEventListener('click', () => {
        cartCount += 1;
        badge.textContent = String(cartCount);
        console.error('TelemetryBeaconWarning: simulated non-fatal checkout analytics error');
        fetch('/api/broken-analytics', { method: 'POST' }).catch(() => {});
      });
    });
  </script>
</body>
</html>
"""


class _MockStoreHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            body = MOCK_STORE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/broken-analytics":
            body = b'{"error": "analytics collector unavailable"}'
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Keep pytest output clean
        return


@pytest.fixture()
def mock_store_url() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    _, port = sock.getsockname()
    sock.close()

    server = ThreadingHTTPServer(("127.0.0.1", port), _MockStoreHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/"
    finally:
        server.shutdown()
        server.server_close()


def _parse_sse_frames(raw_sse: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_sse.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split("event:", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split("data:", 1)[1].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


@pytest.mark.asyncio
async def test_autonomous_flow_and_self_healing_via_fastapi_endpoints(
    tmp_path: Path,
    mock_store_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    test_settings = Settings(
        gemini_api_key=None,
        headless=True,
        default_timeout_ms=1200,
        artifacts_dir=tmp_path / "artifacts",
        database_path=tmp_path / "data" / "test_veriflow.db",
    )
    fastapi_app = create_app(test_settings)

    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        timeout=120.0,
    ) as client:
        # 1. Autonomous plain-English flow via SSE (heuristic fallback when GEMINI_API_KEY unset)
        flow_prompt = (
            "Search for wireless headphones, add the first result to cart, "
            "and verify the cart badge updates to 1"
        )
        async with client.stream(
            "POST",
            "/api/runs",
            json={
                "url": mock_store_url,
                "flow": flow_prompt,
                "timeout_ms": 2000,
                "include_dom_in_steps": True,
            },
        ) as sse_resp:
            assert sse_resp.status_code == 200
            assert "text/event-stream" in sse_resp.headers["content-type"]
            run_id_1 = sse_resp.headers["x-run-id"]
            raw_stream_1 = (await sse_resp.aread()).decode("utf-8")

        events_1 = _parse_sse_frames(raw_stream_1)
        event_names_1 = [name for name, _ in events_1]
        assert "run_started" in event_names_1
        assert "page_loaded" in event_names_1
        assert "step_completed" in event_names_1
        assert event_names_1[-1] == "run_completed"

        # Verify GET /api/runs/:id
        detail_1_resp = await client.get(f"/api/runs/{run_id_1}")
        assert detail_1_resp.status_code == 200
        detail_1 = detail_1_resp.json()
        assert detail_1["status"] == "passed"
        assert detail_1["total_steps"] == 3
        assert len(detail_1["steps"][0]["screenshot_base64"]) > 100
        assert len(detail_1["console_errors"]) >= 1
        assert len(detail_1["network_errors"]) >= 1
        assert len(detail_1["har_summary"]) >= 2
        assert "async_playwright" in detail_1["generated_code"]["python"]
        assert "@playwright/test" in detail_1["generated_code"]["typescript"]

        # Verify screenshot & HAR artifact endpoints
        shot_resp = await client.get(f"/api/runs/{run_id_1}/screenshots/1")
        assert shot_resp.status_code == 200
        assert shot_resp.headers["content-type"] == "image/png"

        har_resp = await client.get(f"/api/runs/{run_id_1}/har")
        assert har_resp.status_code == 200

        # 2. Self-healing run with broken legacy CSS/ID selectors that trigger TimeoutError
        async with client.stream(
            "POST",
            "/api/runs",
            json={
                "url": mock_store_url,
                "flow": "Replay regression suite with stale selectors",
                "timeout_ms": 600,
                "saved_steps": [
                    {
                        "action": "type",
                        "css_selector": "#broken-legacy-search-input-v1",
                        "value": "wireless headphones",
                        "target_role": "searchbox",
                        "target_text": "Search for electronics...",
                        "target_aria_label": "Search products",
                    },
                    {
                        "action": "click",
                        "css_selector": "#broken-add-headphones-btn-v1",
                        "target_role": "button",
                        "target_text": "Add to Cart",
                        "target_aria_label": "Add AeroNC Wireless Headphones to cart",
                    },
                    {
                        "action": "assert_visible",
                        "css_selector": "#broken-cart-counter-v1",
                        "expected_text": "1",
                        "target_role": "status",
                        "target_aria_label": "Cart badge",
                    },
                ],
            },
        ) as sse_resp_2:
            assert sse_resp_2.status_code == 200
            run_id_2 = sse_resp_2.headers["x-run-id"]
            raw_stream_2 = (await sse_resp_2.aread()).decode("utf-8")

        events_2 = _parse_sse_frames(raw_stream_2)
        healed_events = [payload for name, payload in events_2 if name == "SELECTOR_HEALED"]
        assert len(healed_events) == 3
        assert events_2[-1][0] == "run_completed"

        detail_2 = (await client.get(f"/api/runs/{run_id_2}")).json()
        assert detail_2["status"] == "passed"
        assert len(detail_2["healed_selectors"]) == 3
        assert detail_2["healed_selectors"][0]["old_selector"] == "#broken-legacy-search-input-v1"
        assert detail_2["healed_selectors"][0]["new_selector"] == 'input[data-testid="store-search-input"]'
        assert "SELECTOR_HEALED" in detail_2["generated_code"]["python"]
        assert "SELECTOR_HEALED" in detail_2["generated_code"]["typescript"]

        # 3. Verify GET /api/metrics reflects both runs & self-healing telemetry
        metrics_resp = await client.get("/api/metrics")
        assert metrics_resp.status_code == 200
        metrics = metrics_resp.json()
        assert metrics["total_runs"] == 2
        assert metrics["passed_runs"] == 2
        assert metrics["failed_runs"] == 0
        assert metrics["pass_rate"] == 100.0
        assert metrics["total_selectors_healed"] == 3
        assert metrics["self_healing_success_rate"] == 100.0
        assert len(metrics["recent_healed_diffs"]) == 3
