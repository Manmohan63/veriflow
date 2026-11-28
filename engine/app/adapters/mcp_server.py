"""Open Agentic Web / MCP Track adapter: Model Context Protocol JSON-RPC 2.0 server (`POST /mcp`)."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.adapters.bug_reporter import BugReporterAdapter
from app.adapters.ui_graph import UIGraphAdapter
from app.browser_runner import BrowserRunner
from app.codegen import generate_playwright_code
from app.config import Settings, get_settings
from app.orchestrator import RunOrchestrator
from app.schemas import RunCreateRequest, SavedStepSpec
from app.store import RunStore

logger = logging.getLogger(__name__)

MCP_DEFAULT_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS_MANIFEST: list[dict[str, Any]] = [
    {
        "name": "run_e2e_flow",
        "description": (
            "Execute an autonomous plain-English browser QA flow (or saved selector steps) "
            "with automatic self-healing locator recovery, returning pass/fail status, "
            "healed selector diffs, console/network errors, and Playwright test code."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Target web application URL (http/https/data).",
                },
                "flow": {
                    "type": "string",
                    "description": "Plain-English user flow to execute and verify.",
                },
                "saved_steps": {
                    "type": "array",
                    "description": "Optional baseline steps with saved selectors to replay & self-heal.",
                    "items": {"type": "object"},
                },
                "max_steps": {
                    "type": "integer",
                    "default": 15,
                    "minimum": 1,
                    "maximum": 50,
                },
                "timeout_ms": {
                    "type": "integer",
                    "default": 4000,
                    "minimum": 250,
                    "maximum": 60000,
                },
            },
            "required": ["url", "flow"],
        },
    },
    {
        "name": "inspect_dom_accessibility",
        "description": (
            "Load a target URL in headless Chromium and extract the clean ARIA accessibility "
            "tree, interactive DOM elements (role, aria-label, text, bounding_box, css_selector), "
            "and initial console/network errors."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Target URL to inspect.",
                },
                "max_elements": {
                    "type": "integer",
                    "default": 100,
                    "minimum": 1,
                    "maximum": 300,
                },
                "include_screenshot": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include base64 PNG viewport screenshot in MCP content.",
                },
                "viewport_width": {"type": "integer", "default": 1280},
                "viewport_height": {"type": "integer", "default": 800},
            },
            "required": ["url"],
        },
    },
    {
        "name": "generate_playwright_spec",
        "description": (
            "Generate runnable Playwright Python and TypeScript (@playwright/test) E2E test specs "
            "either from an existing VeriFlow run_id or by grounding a plain-English flow against a live URL."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {
                    "type": "string",
                    "description": "Existing VeriFlow run ID to export Playwright specs from.",
                },
                "url": {
                    "type": "string",
                    "description": "Target URL when generating a fresh spec without an existing run_id.",
                },
                "flow": {
                    "type": "string",
                    "description": "Plain-English user flow when generating a fresh spec without run_id.",
                },
                "language": {
                    "type": "string",
                    "enum": ["both", "python", "typescript"],
                    "default": "both",
                },
            },
        },
    },
]


class MCPServerAdapter:
    """Model Context Protocol (MCP) JSON-RPC 2.0 handler exposing VeriFlow QA tools to AI agents."""

    def __init__(
        self,
        *,
        orchestrator: RunOrchestrator,
        store: RunStore,
        ui_graph: Optional[UIGraphAdapter] = None,
        bug_reporter: Optional[BugReporterAdapter] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.store = store
        self.ui_graph = ui_graph
        self.bug_reporter = bug_reporter
        self.settings = settings or get_settings()

    async def handle_jsonrpc_payload(self, payload: Any) -> Optional[dict[str, Any] | list[dict[str, Any]]]:
        """Process a single JSON-RPC 2.0 message or batch array."""
        if isinstance(payload, list):
            if not payload:
                return self._error_response(None, -32600, "Invalid Request: empty batch.")
            responses: list[dict[str, Any]] = []
            for item in payload:
                res = await self._handle_single_message(item)
                if res is not None:
                    responses.append(res)
            return responses if responses else None

        return await self._handle_single_message(payload)

    async def _handle_single_message(self, msg: Any) -> Optional[dict[str, Any]]:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            req_id = msg.get("id") if isinstance(msg, dict) else None
            return self._error_response(req_id, -32600, "Invalid Request: expected JSON-RPC 2.0 object.")

        method = msg.get("method")
        has_id = "id" in msg
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if not isinstance(method, str) or not method:
            return self._error_response(req_id, -32600, "Invalid Request: missing 'method'.")
        if not isinstance(params, dict):
            return self._error_response(req_id, -32602, "Invalid params: 'params' must be an object.")

        # JSON-RPC notifications (no 'id' field) receive no response object
        if method in ("notifications/initialized", "initialized", "notifications/cancelled"):
            return self._success_response(req_id, {}) if has_id else None

        if method == "initialize":
            requested_version = params.get("protocolVersion") or MCP_DEFAULT_PROTOCOL_VERSION
            return self._success_response(
                req_id,
                {
                    "protocolVersion": requested_version,
                    "capabilities": {
                        "tools": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": "veriflow-mcp-server",
                        "version": self.settings.app_version,
                    },
                    "instructions": (
                        "Use inspect_dom_accessibility to inspect live ARIA/DOM selectors, "
                        "run_e2e_flow to autonomously test and self-heal user flows, and "
                        "generate_playwright_spec to export Playwright Python/TypeScript suites."
                    ),
                },
            )

        if method == "ping":
            return self._success_response(req_id, {})

        if method == "tools/list":
            return self._success_response(req_id, {"tools": MCP_TOOLS_MANIFEST})

        if method == "tools/call":
            return await self._handle_tools_call(req_id, params)

        return self._error_response(req_id, -32601, f"Method not found: '{method}'.")

    async def _handle_tools_call(
        self,
        req_id: Any,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        if not isinstance(tool_name, str) or not tool_name:
            return self._error_response(req_id, -32602, "Invalid params: missing tool 'name'.")
        if not isinstance(arguments, dict):
            return self._error_response(req_id, -32602, "Invalid params: 'arguments' must be an object.")

        try:
            if tool_name == "run_e2e_flow":
                result = await self._tool_run_e2e_flow(arguments)
                return self._success_response(req_id, result)
            if tool_name == "inspect_dom_accessibility":
                result = await self._tool_inspect_dom_accessibility(arguments)
                return self._success_response(req_id, result)
            if tool_name == "generate_playwright_spec":
                result = await self._tool_generate_playwright_spec(arguments)
                return self._success_response(req_id, result)
        except ValidationError as val_err:
            return self._error_response(req_id, -32602, f"Invalid tool arguments: {val_err}")
        except ValueError as arg_err:
            return self._error_response(req_id, -32602, str(arg_err))
        except Exception as exc:
            logger.exception("MCP tool '%s' execution error", tool_name)
            err_payload = {"error": f"{type(exc).__name__}: {exc}", "tool": tool_name}
            return self._success_response(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(err_payload)}],
                    "structuredContent": err_payload,
                    "isError": True,
                },
            )

        return self._error_response(req_id, -32602, f"Unknown tool: '{tool_name}'.")

    async def _tool_run_e2e_flow(self, args: dict[str, Any]) -> dict[str, Any]:
        saved_raw = args.get("saved_steps")
        saved_steps = (
            [SavedStepSpec.model_validate(item) for item in saved_raw]
            if isinstance(saved_raw, list)
            else None
        )
        run_request = RunCreateRequest(
            url=args.get("url", ""),
            flow=args.get("flow", ""),
            saved_steps=saved_steps,
            max_steps=int(args.get("max_steps", 15)),
            timeout_ms=int(args.get("timeout_ms", 4000)),
            include_dom_in_steps=True,
        )
        run_id = self.orchestrator.create_run_id()
        async for _event_name, _event_data in self.orchestrator.execute_and_stream(
            run_request, run_id=run_id
        ):
            pass

        detail = self.store.get_run(run_id)
        if detail is None:
            raise RuntimeError(f"Run '{run_id}' did not persist properly.")

        structured: dict[str, Any] = {
            "run_id": detail.id,
            "status": detail.status,
            "summary": detail.summary,
            "planner_mode": detail.planner_mode,
            "duration_ms": detail.duration_ms,
            "total_steps": detail.total_steps,
            "healed_selectors": [
                {
                    "step_index": h.step_index,
                    "old_selector": h.old_selector,
                    "new_selector": h.new_selector,
                    "confidence": h.confidence,
                }
                for h in detail.healed_selectors
            ],
            "console_errors": [e.model_dump(mode="json") for e in detail.console_errors],
            "network_errors": [e.model_dump(mode="json") for e in detail.network_errors],
            "generated_code": detail.generated_code.model_dump(),
        }
        if self.bug_reporter is not None and (
            detail.status == "failed" or detail.console_errors or detail.network_errors
        ):
            structured["bug_report_title"] = self.bug_reporter.build_report(detail).title

        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(structured, indent=2, ensure_ascii=False),
                }
            ],
            "structuredContent": structured,
            "isError": detail.status == "failed",
        }

    async def _tool_inspect_dom_accessibility(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://", "data:", "about:")):
            raise ValueError("url must start with http://, https://, data:, or about:")

        max_elements = max(1, min(300, int(args.get("max_elements", 100))))
        include_screenshot = bool(args.get("include_screenshot", False))
        vw = int(args.get("viewport_width", 1280))
        vh = int(args.get("viewport_height", 800))

        inspect_id = f"mcp_inspect_{uuid.uuid4().hex[:10]}"
        async with BrowserRunner(
            run_id=inspect_id,
            settings=self.settings,
            viewport_width=vw,
            viewport_height=vh,
            record_har=False,
        ) as runner:
            await runner.navigate(url)
            elements, aria_tree = await runner.extract_dom_and_accessibility(
                max_elements=max_elements
            )
            title = await runner.page.title()
            screenshot_b64 = ""
            if include_screenshot:
                screenshot_b64, _ = await runner.capture_screenshot(0, suffix="mcp")
            console_errs, net_errs, _ = runner.drain_step_telemetry()

        if self.ui_graph is not None:
            self.ui_graph.register_page_components(
                page_id=url.rstrip("/") if url.count("/") > 2 else url,
                url=url,
                title=title,
                elements=elements,
            )

        structured = {
            "url": url,
            "title": title,
            "element_count": len(elements),
            "interactive_elements": [
                el.model_dump(mode="json", by_alias=True, exclude_none=True)
                for el in elements
            ],
            "accessibility_tree": aria_tree,
            "console_errors": [e.model_dump(mode="json") for e in console_errs],
            "network_errors": [e.model_dump(mode="json") for e in net_errs],
        }

        content_blocks: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": json.dumps(structured, indent=2, ensure_ascii=False),
            }
        ]
        if include_screenshot and screenshot_b64:
            content_blocks.append(
                {
                    "type": "image",
                    "data": screenshot_b64,
                    "mimeType": "image/png",
                }
            )

        return {
            "content": content_blocks,
            "structuredContent": structured,
            "isError": False,
        }

    async def _tool_generate_playwright_spec(self, args: dict[str, Any]) -> dict[str, Any]:
        run_id = (args.get("run_id") or "").strip()
        language = str(args.get("language") or "both").lower()
        if language not in ("both", "python", "typescript"):
            raise ValueError("language must be 'both', 'python', or 'typescript'.")

        if run_id:
            record = self.store.get_run(run_id)
            if record is None:
                raise ValueError(f"Run '{run_id}' not found.")
            code = record.generated_code
            if not code.python.strip():
                code = generate_playwright_code(
                    url=record.url, flow=record.flow, steps=record.steps
                )
            source_run_id = record.id
            status_val = record.status
        else:
            url = str(args.get("url") or "").strip()
            flow = str(args.get("flow") or "").strip()
            if not url or not flow:
                raise ValueError("Provide either 'run_id' or both 'url' and 'flow'.")

            req = RunCreateRequest(url=url, flow=flow, include_dom_in_steps=True)
            source_run_id = self.orchestrator.create_run_id()
            async for _ev, _data in self.orchestrator.execute_and_stream(
                req, run_id=source_run_id
            ):
                pass
            record = self.store.get_run(source_run_id)
            if record is None:
                raise RuntimeError("Failed to retrieve executed run for spec generation.")
            code = record.generated_code
            status_val = record.status

        structured: dict[str, Any] = {
            "run_id": source_run_id,
            "run_status": status_val,
        }
        if language in ("both", "python"):
            structured["python"] = code.python
        if language in ("both", "typescript"):
            structured["typescript"] = code.typescript

        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(structured, indent=2, ensure_ascii=False),
                }
            ],
            "structuredContent": structured,
            "isError": False,
        }

    @staticmethod
    def _success_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": result,
        }

    @staticmethod
    def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": code,
                "message": message,
            },
        }


def create_mcp_router(mcp_adapter: MCPServerAdapter) -> APIRouter:
    """FastAPI router mounting the Model Context Protocol JSON-RPC endpoint at `POST /mcp`."""
    router = APIRouter(tags=["adapter:mcp"])

    @router.get("/mcp", summary="MCP server metadata and available tool discovery")
    async def mcp_discovery() -> dict[str, Any]:
        return {
            "protocol": "mcp",
            "protocolVersion": MCP_DEFAULT_PROTOCOL_VERSION,
            "transport": "streamable-http-jsonrpc",
            "endpoint": "/mcp",
            "tools": [tool["name"] for tool in MCP_TOOLS_MANIFEST],
        }

    @router.post("/mcp", summary="Model Context Protocol (MCP) JSON-RPC 2.0 endpoint")
    async def mcp_jsonrpc_endpoint(request: Request) -> Response:
        raw_body = await request.body()
        try:
            decoded = json.loads(raw_body.decode("utf-8"))
        except Exception:
            err = MCPServerAdapter._error_response(
                None, -32700, "Parse error: invalid JSON payload."
            )
            return JSONResponse(content=err, status_code=status.HTTP_200_OK)

        response_payload = await mcp_adapter.handle_jsonrpc_payload(decoded)
        if response_payload is None:
            return Response(status_code=status.HTTP_202_ACCEPTED)
        return JSONResponse(content=response_payload, status_code=status.HTTP_200_OK)

    return router
