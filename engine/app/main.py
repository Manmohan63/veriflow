"""FastAPI HTTP & SSE entrypoint for the VeriFlow autonomous QA and self-healing engine."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app.adapters import register_sponsor_adapters
from app.config import Settings, get_settings
from app.orchestrator import RunOrchestrator
from app.schemas import (
    MetricsResponse,
    RunCreateRequest,
    RunDetailResponse,
    RunSummaryItem,
)
from app.self_healer import SelfHealer
from app.store import RunStore
from app.vision_planner import VisionPlanner


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def format_sse_message(event: str, data: dict[str, Any]) -> str:
    """Serialize an event type and JSON dictionary into standard Server-Sent Events wire format."""
    serialized = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {serialized}\n\n"


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Application factory creating a configured VeriFlow FastAPI service."""
    settings = custom_settings or get_settings()
    _configure_logging(settings.log_level)

    store = RunStore(settings=settings)
    planner = VisionPlanner(settings=settings)
    healer = SelfHealer(settings=settings)
    orchestrator = RunOrchestrator(
        settings=settings,
        store=store,
        planner=planner,
        healer=healer,
    )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
        settings.database_path.parent.mkdir(parents=True, exist_ok=True)
        app_instance.state.settings = settings
        app_instance.state.store = store
        app_instance.state.orchestrator = orchestrator
        yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Autonomous browser QA and self-healing E2E testing service powered by "
            "Playwright async Chromium and Gemini 2.5 Flash."
        ),
        lifespan=lifespan,
    )

    application.state.settings = settings
    application.state.store = store
    application.state.orchestrator = orchestrator

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Run-Id"],
    )

    def get_orchestrator() -> RunOrchestrator:
        return application.state.orchestrator

    def get_store() -> RunStore:
        return application.state.store

    @application.get("/health", tags=["system"])
    async def health_check() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.app_version,
            "planner_mode": planner.active_planner_source,
            "gemini_configured": bool(settings.resolve_gemini_api_key()),
        }

    @application.post(
        "/api/runs",
        tags=["runs"],
        summary="Execute an autonomous or saved E2E flow and stream step events via SSE",
    )
    async def create_and_stream_run(
        payload: RunCreateRequest,
        orch: RunOrchestrator = Depends(get_orchestrator),
    ) -> StreamingResponse:
        run_id = orch.create_run_id()

        async def event_stream() -> AsyncIterator[str]:
            async for event_name, event_data in orch.execute_and_stream(payload, run_id=run_id):
                yield format_sse_message(event_name, event_data)

        headers = {
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Run-Id": run_id,
        }
        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers=headers,
        )

    @application.get(
        "/api/runs",
        response_model=list[RunSummaryItem],
        tags=["runs"],
        summary="List recent E2E test runs",
    )
    async def list_runs(
        limit: int = Query(default=50, ge=1, le=200),
        run_store: RunStore = Depends(get_store),
    ) -> list[RunSummaryItem]:
        return run_store.list_runs(limit=limit)

    @application.get(
        "/api/runs/{run_id}",
        response_model=RunDetailResponse,
        tags=["runs"],
        summary="Retrieve full run details, screenshots, healed selectors, errors, and generated Playwright code",
    )
    async def get_run_detail(
        run_id: str,
        run_store: RunStore = Depends(get_store),
    ) -> RunDetailResponse:
        record = run_store.get_run(run_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        return record

    @application.get(
        "/api/runs/{run_id}/screenshots/{step_index}",
        tags=["runs"],
        summary="Download raw PNG screenshot for a specific step",
    )
    async def get_step_screenshot(
        run_id: str,
        step_index: int,
        run_store: RunStore = Depends(get_store),
    ) -> FileResponse:
        record = run_store.get_run(run_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        for step in record.steps:
            if step.step_index == step_index and step.screenshot_path:
                img_path = Path(step.screenshot_path)
                if img_path.exists():
                    return FileResponse(path=str(img_path), media_type="image/png")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Screenshot for step {step_index} of run '{run_id}' not found.",
        )

    @application.get(
        "/api/runs/{run_id}/har",
        tags=["runs"],
        summary="Download the recorded network HAR archive for a run",
    )
    async def get_run_har(
        run_id: str,
        run_store: RunStore = Depends(get_store),
    ) -> FileResponse:
        record = run_store.get_run(run_id)
        if record is None or not record.har_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"HAR archive for run '{run_id}' not found.",
            )
        har_file = Path(record.har_path)
        if not har_file.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"HAR file on disk for run '{run_id}' is missing.",
            )
        return FileResponse(
            path=str(har_file),
            media_type="application/json",
            filename=f"{run_id}.har",
        )

    @application.get(
        "/api/metrics",
        response_model=MetricsResponse,
        tags=["metrics"],
        summary="Retrieve aggregate QA pass rates, self-healing statistics, and error counts",
    )
    async def get_metrics(
        run_store: RunStore = Depends(get_store),
    ) -> MetricsResponse:
        return run_store.get_metrics()

    register_sponsor_adapters(
        application,
        settings=settings,
        store=store,
        orchestrator=orchestrator,
    )

    return application


app = create_app()
