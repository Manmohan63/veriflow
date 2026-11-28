"""Tests for pluggable sponsor-track adapters: MCP server, UI State Graph, and Bug Reporter."""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.adapters.bug_reporter import BugReporterAdapter
from app.adapters.ui_graph import StateTransitionInput, UIGraphAdapter
from app.config import Settings
from app.main import create_app
from app.schemas import (
    BoundingBox,
    ConsoleErrorEntry,
    GeneratedCode,
    InteractiveElement,
    NetworkErrorEntry,
    PlannedAction,
    RunDetailResponse,
    SelectorHealedDiff,
    StepRecord,
    utc_now,
)

ADAPTER_TEST_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>MCP Checkout Demo</title>
</head>
<body>
  <header>
    <input id="q" type="search" aria-label="Search catalog" placeholder="Search items..." />
    <span data-testid="cart-badge" role="status" aria-label="Cart badge">0</span>
  </header>
  <main>
    <button data-testid="buy-headphones" aria-label="Add wireless headphones to cart">Add to Cart</button>
  </main>
  <script>
    const badge = document.querySelector('[data-testid="cart-badge"]');
    document.querySelector('[data-testid="buy-headphones"]').addEventListener('click', () => {
      badge.textContent = '1';
      console.error('CartSyncWarning: minor background sync error');
      fetch('/api/telemetry-fail', { method: 'POST' }).catch(() => {});
    });
  </script>
</body>
</html>
"""


class _AdapterDemoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            body = ADAPTER_TEST_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/telemetry-fail":
            body = b'{"detail": "upstream gateway timeout"}'
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


@pytest.fixture()
def demo_app_url() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    _, port = sock.getsockname()
    sock.close()

    server = ThreadingHTTPServer(("127.0.0.1", port), _AdapterDemoHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/"
    finally:
        server.shutdown()
        server.server_close()


def test_ui_graph_adapter_regression_impact_and_neo4j_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Point NEO4J_URI at anclosed local port to verify automatic NetworkX/JSON fallback
    monkeypatch.setenv("NEO4J_URI", "bolt://127.0.0.1:17999")
    graph_file = tmp_path / "ui_state_graph.json"
    settings = Settings(
        neo4j_uri="bolt://127.0.0.1:17999",
        ui_graph_path=graph_file,
        artifacts_dir=tmp_path / "artifacts",
        database_path=tmp_path / "data" / "veriflow.db",
    )

    graph = UIGraphAdapter(settings=settings)

    # Model directed chain: /catalog -> /product/1 -> /cart -> /checkout -> /confirmation
    graph.record_transition(
        StateTransitionInput(
            from_page="https://shop.example/catalog",
            to_page="https://shop.example/product/1",
            action="click",
            selector='a[data-testid="product-card-1"]',
            button_text="Wireless Headphones",
            flow="Guest Checkout E2E",
            run_id="run_001",
        )
    )
    graph.record_transition(
        StateTransitionInput(
            from_page="https://shop.example/product/1",
            to_page="https://shop.example/cart",
            action="click",
            selector="#add-to-cart-btn",
            button_text="Add to Cart",
            healed_from="#legacy-buy-btn",
            flow="Guest Checkout E2E",
            run_id="run_001",
        )
    )
    graph.record_transition(
        StateTransitionInput(
            from_page="https://shop.example/product/1",
            to_page="https://shop.example/cart",
            action="click",
            selector="#add-to-cart-btn",
            button_text="Add to Cart",
            flow="Promo Code Cart Validation",
            run_id="run_002",
        )
    )
    graph.record_transition(
        StateTransitionInput(
            from_page="https://shop.example/cart",
            to_page="https://shop.example/checkout",
            action="click",
            selector='button[data-testid="proceed-checkout"]',
            button_text="Checkout",
            flow="Guest Checkout E2E",
            run_id="run_001",
        )
    )
    graph.record_transition(
        StateTransitionInput(
            from_page="https://shop.example/checkout",
            to_page="https://shop.example/confirmation",
            action="click",
            selector='button[data-testid="place-order"]',
            button_text="Place Order",
            flow="Guest Checkout E2E",
            run_id="run_001",
        )
    )

    assert graph_file.exists()
    assert "networkx_json" in graph.active_backend

    # Reload from local JSON persistence into a clean instance (with NEO4J_URI unset)
    monkeypatch.delenv("NEO4J_URI", raising=False)
    reloaded = UIGraphAdapter(
        settings=Settings(
            neo4j_uri=None,
            ui_graph_path=graph_file,
            artifacts_dir=tmp_path / "artifacts",
            database_path=tmp_path / "data" / "veriflow.db",
        )
    )
    exported = reloaded.export_graph()
    assert exported["node_count"] == 5
    assert exported["edge_count"] == 4
    assert any("TRIGGERS_ACTION" in stmt for stmt in exported["cypher_export"])

    # Query regression impact when `#add-to-cart-btn` (or its legacy healed alias) changes
    impact = reloaded.analyze_regression_impact(selector="#legacy-buy-btn")
    assert impact.risk_level in ("high", "critical")
    assert "#add-to-cart-btn" in impact.matched_selectors
    assert "https://shop.example/product/1" in impact.origin_pages
    assert "https://shop.example/cart" in impact.downstream_pages
    assert "https://shop.example/checkout" in impact.downstream_pages
    assert "https://shop.example/confirmation" in impact.downstream_pages
    assert set(impact.impacted_flows) == {
        "Guest Checkout E2E",
        "Promo Code Cart Validation",
    }


def test_bug_reporter_generates_github_and_jira_markdown_payloads() -> None:
    now = utc_now()
    dummy_el = InteractiveElement(
        element_id=5,
        tag="button",
        role="button",
        aria_label="Submit order",
        text="Place Order",
        bounding_box=BoundingBox(x=400, y=520, width=160, height=44),
        css_selector='button[data-testid="submit-order"]',
    )
    healed_diff = SelectorHealedDiff(
        step_index=1,
        action="click",
        old_selector="#submit-order-old",
        new_selector='button[data-testid="submit-order"]',
        confidence=0.91,
        score_breakdown={"semantic_text": 0.95, "aria_role": 1.0},
        matched_element=dummy_el,
        reason="Re-grounded submit button.",
    )
    failed_run = RunDetailResponse(
        id="run_bug_demo01",
        url="https://checkout.example/pay",
        flow="Click Place Order and verify Order Confirmed is visible",
        status="failed",
        planner_mode="heuristic_fallback",
        created_at=now,
        completed_at=now,
        duration_ms=1840.0,
        total_steps=2,
        steps=[
            StepRecord(
                step_index=1,
                planned_action=PlannedAction(
                    action="click",
                    css_selector="#submit-order-old",
                    target_text="Place Order",
                    confidence=0.9,
                    planner_source="heuristic_fallback",
                ),
                status="healed",
                selector_used='button[data-testid="submit-order"]',
                healed_diff=healed_diff,
            ),
            StepRecord(
                step_index=2,
                planned_action=PlannedAction(
                    action="assert_visible",
                    css_selector="#order-confirmation-banner",
                    expected_text="Order Confirmed",
                    confidence=0.85,
                    planner_source="heuristic_fallback",
                ),
                status="failed",
                selector_used="#order-confirmation-banner",
                error_message="TimeoutError: Locator '#order-confirmation-banner' not visible",
            ),
        ],
        healed_selectors=[healed_diff],
        console_errors=[
            ConsoleErrorEntry(
                level="pageerror",
                text="TypeError: Cannot read properties of null (reading 'transactionId')\n    at checkout.js:142:19",
                source_url="https://checkout.example/static/checkout.js",
                line_number=142,
                step_index=1,
            )
        ],
        network_errors=[
            NetworkErrorEntry(
                method="POST",
                url="https://checkout.example/api/v1/orders",
                status=503,
                failure_text="HTTP 503 Service Unavailable",
                resource_type="fetch",
                duration_ms=412.5,
                step_index=1,
            )
        ],
        generated_code=GeneratedCode(python="", typescript=""),
        error="TimeoutError: Locator '#order-confirmation-banner' not visible",
    )

    reporter = BugReporterAdapter()
    bundle = reporter.build_report(failed_run)

    assert bundle.severity == "Critical"
    assert bundle.priority == "Highest"
    assert len(bundle.reproduction_steps) == 3
    assert bundle.failed_network_requests[0]["status_code"] == 503
    assert "TypeError: Cannot read properties of null" in bundle.console_stack_traces[0]["message"]

    # Verify GitHub Issue markdown payload
    gh_md = bundle.github_issue.body
    assert "## Steps to Reproduce" in gh_md
    assert "503" in gh_md
    assert "TypeError: Cannot read properties of null" in gh_md
    assert "SELECTOR_HEALED" in gh_md
    assert "```typescript" in gh_md
    assert "```python" in gh_md
    assert "bug" in bundle.github_issue.labels

    # Verify Jira REST payload
    assert bundle.jira_issue.fields["issuetype"]["name"] == "Bug"
    assert bundle.jira_issue.fields["priority"]["name"] == "Highest"
    assert "https://checkout.example/api/v1/orders" in bundle.jira_issue.fields["description"]


@pytest.mark.asyncio
async def test_mcp_jsonrpc_endpoint_and_adapter_routes_end_to_end(
    tmp_path: Path,
    demo_app_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("NEO4J_URI", raising=False)

    settings = Settings(
        gemini_api_key=None,
        neo4j_uri=None,
        headless=True,
        artifacts_dir=tmp_path / "artifacts",
        database_path=tmp_path / "data" / "mcp_test.db",
        ui_graph_path=tmp_path / "data" / "mcp_graph.json",
    )
    app = create_app(settings)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        timeout=120.0,
    ) as client:
        # 1. MCP `initialize`
        init_resp = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            },
        )
        assert init_resp.status_code == 200
        init_body = init_resp.json()
        assert init_body["result"]["serverInfo"]["name"] == "veriflow-mcp-server"
        assert "tools" in init_body["result"]["capabilities"]

        # 2. MCP `tools/list`
        list_resp = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
        assert tool_names == {
            "run_e2e_flow",
            "inspect_dom_accessibility",
            "generate_playwright_spec",
        }

        # 3. MCP `tools/call` -> `inspect_dom_accessibility`
        inspect_resp = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "inspect_dom_accessibility",
                    "arguments": {
                        "url": demo_app_url,
                        "include_screenshot": True,
                    },
                },
            },
        )
        inspect_result = inspect_resp.json()["result"]
        assert inspect_result["isError"] is False
        assert inspect_result["structuredContent"]["element_count"] >= 3
        assert any(block["type"] == "image" for block in inspect_result["content"])

        # 4. MCP `tools/call` -> `run_e2e_flow`
        flow_str = (
            "Search for headphones, add the first result to cart, "
            "and verify the cart badge updates to 1"
        )
        run_resp = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "run_e2e_flow",
                    "arguments": {
                        "url": demo_app_url,
                        "flow": flow_str,
                    },
                },
            },
        )
        run_result = run_resp.json()["result"]
        assert run_result["isError"] is False
        run_id = run_result["structuredContent"]["run_id"]
        assert run_result["structuredContent"]["status"] == "passed"

        # 5. MCP `tools/call` -> `generate_playwright_spec`
        spec_resp = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "generate_playwright_spec",
                    "arguments": {
                        "run_id": run_id,
                        "language": "both",
                    },
                },
            },
        )
        spec_structured = spec_resp.json()["result"]["structuredContent"]
        assert "async_playwright" in spec_structured["python"]
        assert "@playwright/test" in spec_structured["typescript"]

        # 6. Verify UI Knowledge Graph auto-ingested transitions from the MCP E2E run
        graph_resp = await client.get("/api/adapters/graph")
        assert graph_resp.status_code == 200
        assert graph_resp.json()["edge_count"] >= 2

        impact_resp = await client.get(
            "/api/adapters/graph/impact",
            params={"selector": 'button[data-testid="buy-headphones"]'},
        )
        assert impact_resp.status_code == 200
        assert flow_str in impact_resp.json()["impacted_flows"]

        # 7. Verify Bug Reporter route produces GitHub & Jira markdown with captured 502 + console.error
        bug_resp = await client.get(f"/api/runs/{run_id}/bug-report")
        assert bug_resp.status_code == 200
        bug_json = bug_resp.json()
        assert "502" in bug_json["github_issue"]["body"]
        assert "CartSyncWarning" in bug_json["github_issue"]["body"]
