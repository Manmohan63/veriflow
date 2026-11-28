"""Pluggable sponsor-track integrations for VeriFlow (MCP, Knowledge Graph, and Bug Reporter)."""

from __future__ import annotations

from fastapi import FastAPI

from app.adapters.bug_reporter import (
    BugReportBundle,
    BugReporterAdapter,
    create_bug_reporter_router,
)
from app.adapters.mcp_server import (
    MCP_TOOLS_MANIFEST,
    MCPServerAdapter,
    create_mcp_router,
)
from app.adapters.ui_graph import (
    RegressionImpactReport,
    StateTransitionInput,
    UIGraphAdapter,
    create_ui_graph_router,
)
from app.config import Settings
from app.orchestrator import RunOrchestrator
from app.store import RunStore


def register_sponsor_adapters(
    app: FastAPI,
    *,
    settings: Settings,
    store: RunStore,
    orchestrator: RunOrchestrator,
) -> None:
    """Attach pluggable MCP, UI Knowledge Graph, and Bug Reporter adapters to FastAPI."""
    ui_graph = UIGraphAdapter(settings=settings)
    bug_reporter = BugReporterAdapter(settings=settings)
    mcp_server = MCPServerAdapter(
        orchestrator=orchestrator,
        store=store,
        ui_graph=ui_graph,
        bug_reporter=bug_reporter,
        settings=settings,
    )

    orchestrator.register_completion_hook(ui_graph.ingest_run)

    app.state.ui_graph = ui_graph
    app.state.bug_reporter = bug_reporter
    app.state.mcp_server = mcp_server

    app.include_router(create_mcp_router(mcp_server))
    app.include_router(create_ui_graph_router(ui_graph))
    app.include_router(create_bug_reporter_router(bug_reporter, store))


__all__ = [
    "BugReportBundle",
    "BugReporterAdapter",
    "MCP_TOOLS_MANIFEST",
    "MCPServerAdapter",
    "RegressionImpactReport",
    "StateTransitionInput",
    "UIGraphAdapter",
    "register_sponsor_adapters",
]
