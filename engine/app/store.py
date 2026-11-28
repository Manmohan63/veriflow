"""SQLite-backed persistence and metrics aggregation store for VeriFlow test runs."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from app.config import Settings, get_settings
from app.schemas import (
    MetricsResponse,
    RunDetailResponse,
    RunSummaryItem,
    SelectorHealedDiff,
)


class RunStore:
    """Thread-safe SQLite store for run records, healed diffs, and operational QA metrics."""

    def __init__(self, db_path: Optional[Path] = None, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        self.db_path = db_path or cfg.database_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    planner_mode TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    duration_ms REAL NOT NULL DEFAULT 0.0,
                    payload_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_runs_created_at ON runs(created_at DESC);

                CREATE TABLE IF NOT EXISTS healing_counters (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    total_attempts INTEGER NOT NULL DEFAULT 0,
                    total_healed INTEGER NOT NULL DEFAULT 0
                );

                INSERT OR IGNORE INTO healing_counters (id, total_attempts, total_healed)
                VALUES (1, 0, 0);
                """
            )

    def save_run(self, run: RunDetailResponse) -> None:
        """Insert or update a RunDetailResponse record."""
        payload = json.dumps(run.model_dump(mode="json", by_alias=True), ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (id, status, planner_mode, created_at, completed_at, duration_ms, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    planner_mode = excluded.planner_mode,
                    completed_at = excluded.completed_at,
                    duration_ms = excluded.duration_ms,
                    payload_json = excluded.payload_json
                """,
                (
                    run.id,
                    run.status,
                    run.planner_mode,
                    run.created_at.isoformat(),
                    run.completed_at.isoformat() if run.completed_at else None,
                    run.duration_ms,
                    payload,
                ),
            )

    def get_run(self, run_id: str) -> Optional[RunDetailResponse]:
        """Fetch a full RunDetailResponse by ID, or None if not found."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM runs WHERE id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        return RunDetailResponse.model_validate_json(row["payload_json"])

    def list_runs(self, limit: int = 50) -> list[RunSummaryItem]:
        """Return recent runs ordered newest first."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        summaries: list[RunSummaryItem] = []
        for row in rows:
            detail = RunDetailResponse.model_validate_json(row["payload_json"])
            summaries.append(
                RunSummaryItem(
                    id=detail.id,
                    url=detail.url,
                    flow=detail.flow,
                    status=detail.status,
                    planner_mode=detail.planner_mode,
                    created_at=detail.created_at,
                    completed_at=detail.completed_at,
                    duration_ms=detail.duration_ms,
                    total_steps=detail.total_steps,
                    healed_count=len(detail.healed_selectors),
                    console_error_count=len(detail.console_errors),
                    network_error_count=len(detail.network_errors),
                )
            )
        return summaries

    def record_healing_attempt(self, succeeded: bool) -> None:
        """Increment global healing attempt and success counters."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE healing_counters
                SET total_attempts = total_attempts + 1,
                    total_healed = total_healed + ?
                WHERE id = 1
                """,
                (1 if succeeded else 0,),
            )

    def get_metrics(self) -> MetricsResponse:
        """Aggregate QA pass rate, step confidence, errors, and self-healing telemetry."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM runs ORDER BY created_at DESC"
            ).fetchall()
            counter_row = conn.execute(
                "SELECT total_attempts, total_healed FROM healing_counters WHERE id = 1"
            ).fetchone()

        total_runs = len(rows)
        passed_runs = 0
        failed_runs = 0
        running_runs = 0
        total_steps = 0
        completed_durations: list[float] = []
        step_confidences: list[float] = []
        total_console_errors = 0
        total_network_errors = 0
        planner_usage: dict[str, int] = {}
        all_healed_diffs: list[SelectorHealedDiff] = []

        for row in rows:
            run = RunDetailResponse.model_validate_json(row["payload_json"])
            if run.status == "passed":
                passed_runs += 1
            elif run.status == "failed":
                failed_runs += 1
            else:
                running_runs += 1

            if run.status in ("passed", "failed") and run.duration_ms > 0:
                completed_durations.append(run.duration_ms)

            planner_usage[run.planner_mode] = planner_usage.get(run.planner_mode, 0) + 1
            total_steps += len(run.steps)
            total_console_errors += len(run.console_errors)
            total_network_errors += len(run.network_errors)
            all_healed_diffs.extend(run.healed_selectors)

            for step in run.steps:
                step_confidences.append(step.planned_action.confidence)

        finished_runs = passed_runs + failed_runs
        pass_rate = round((passed_runs / finished_runs) * 100.0, 2) if finished_runs > 0 else 0.0

        db_attempts = int(counter_row["total_attempts"]) if counter_row else 0
        db_healed = int(counter_row["total_healed"]) if counter_row else 0
        total_healed = max(db_healed, len(all_healed_diffs))
        total_attempts = max(db_attempts, total_healed)
        healing_rate = (
            round((total_healed / total_attempts) * 100.0, 2) if total_attempts > 0 else 0.0
        )

        avg_duration = (
            round(sum(completed_durations) / len(completed_durations), 2)
            if completed_durations
            else 0.0
        )
        avg_confidence = (
            round(sum(step_confidences) / len(step_confidences), 4)
            if step_confidences
            else 0.0
        )

        all_healed_diffs.sort(key=lambda d: d.timestamp, reverse=True)

        return MetricsResponse(
            total_runs=total_runs,
            passed_runs=passed_runs,
            failed_runs=failed_runs,
            running_runs=running_runs,
            pass_rate=pass_rate,
            total_steps_executed=total_steps,
            total_healing_attempts=total_attempts,
            total_selectors_healed=total_healed,
            self_healing_success_rate=healing_rate,
            avg_run_duration_ms=avg_duration,
            avg_step_confidence=avg_confidence,
            total_console_errors=total_console_errors,
            total_network_errors=total_network_errors,
            planner_usage=planner_usage,
            recent_healed_diffs=all_healed_diffs[:10],
        )
