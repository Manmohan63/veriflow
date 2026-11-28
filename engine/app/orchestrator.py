"""End-to-end QA run orchestrator streaming real-time SSE events."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Optional

from app.browser_runner import BrowserRunner
from app.codegen import generate_playwright_code
from app.config import Settings, get_settings
from app.schemas import (
    GeneratedCode,
    PlannedAction,
    PlannerSource,
    RunCreateRequest,
    RunDetailResponse,
    SavedStepSpec,
    SelectorHealedDiff,
    StepRecord,
    utc_now,
)
from app.self_healer import SelfHealer
from app.store import RunStore
from app.vision_planner import VisionPlanner

logger = logging.getLogger(__name__)


class RunOrchestrator:
    """Executes autonomous or saved-step E2E runs with self-healing and yields live SSE events."""

    def __init__(
        self,
        *,
        settings: Optional[Settings] = None,
        store: Optional[RunStore] = None,
        planner: Optional[VisionPlanner] = None,
        healer: Optional[SelfHealer] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.store = store or RunStore(settings=self.settings)
        self.planner = planner or VisionPlanner(settings=self.settings)
        self.healer = healer or SelfHealer(settings=self.settings)
        self._completion_hooks: list[Callable[[RunDetailResponse], Any]] = []

    def register_completion_hook(self, hook: Callable[[RunDetailResponse], Any]) -> None:
        """Register an optional observer callback invoked when a run finalizes."""
        self._completion_hooks.append(hook)

    def create_run_id(self) -> str:
        return f"run_{uuid.uuid4().hex[:12]}"

    async def execute_and_stream(
        self,
        request: RunCreateRequest,
        *,
        run_id: Optional[str] = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Run the browser flow and yield `(event_name, payload_dict)` tuples for SSE streaming."""
        active_run_id = run_id or self.create_run_id()
        started_wall = utc_now()
        started_perf = time.perf_counter()

        planner_mode: PlannerSource = (
            "recorded_step"
            if request.saved_steps
            else self.planner.active_planner_source
        )

        run_record = RunDetailResponse(
            id=active_run_id,
            url=request.url,
            flow=request.flow,
            status="running",
            planner_mode=planner_mode,
            created_at=started_wall,
            generated_code=GeneratedCode(python="", typescript=""),
            metadata=request.metadata,
        )
        self.store.save_run(run_record)

        yield (
            "run_started",
            {
                "run_id": active_run_id,
                "url": request.url,
                "flow": request.flow,
                "planner_mode": planner_mode,
                "timestamp": started_wall.isoformat(),
            },
        )

        steps: list[StepRecord] = []
        healed_selectors: list[SelectorHealedDiff] = []
        run_error: Optional[str] = None
        flow_completed = False
        runner_har_path: Optional[Path] = None

        runner = BrowserRunner(
            run_id=active_run_id,
            settings=self.settings,
            headless=request.headless,
            viewport_width=request.viewport_width,
            viewport_height=request.viewport_height,
            record_har=request.record_har,
        )

        try:
            async with runner:
                runner_har_path = runner.har_path
                runner.set_step_index(0)
                await runner.navigate(request.url)
                current_observation = await runner.observe(
                    0,
                    drain_telemetry=True,
                    screenshot_suffix="initial",
                )

                yield (
                    "page_loaded",
                    {
                        "run_id": active_run_id,
                        "url": current_observation.url,
                        "title": current_observation.title,
                        "dom_element_count": len(current_observation.interactive_elements),
                        "console_error_count": len(current_observation.console_errors),
                        "network_error_count": len(current_observation.network_errors),
                    },
                )

                max_steps = (
                    len(request.saved_steps)
                    if request.saved_steps is not None
                    else min(request.max_steps, self.settings.max_steps_per_run)
                )

                for step_index in range(1, max_steps + 1):
                    step_start_perf = time.perf_counter()
                    runner.set_step_index(step_index)

                    if request.saved_steps is not None:
                        saved_spec = request.saved_steps[step_index - 1]
                        planned = self._saved_step_to_planned(saved_spec)
                    else:
                        planned = await self.planner.plan_next_action(
                            flow=request.flow,
                            observation=current_observation,
                            step_history=steps,
                        )

                    yield (
                        "step_started",
                        {
                            "run_id": active_run_id,
                            "step_index": step_index,
                            "action": planned.action,
                            "css_selector": planned.css_selector,
                            "value": planned.value,
                            "expected_text": planned.expected_text,
                            "confidence": planned.confidence,
                            "reasoning": planned.reasoning,
                            "planner_source": planned.planner_source,
                        },
                    )

                    if planned.action == "done":
                        flow_completed = True
                        break

                    selector_used: Optional[str] = planned.css_selector
                    healed_diff: Optional[SelectorHealedDiff] = None
                    step_error: Optional[str] = None
                    prior_attempts = self.healer.total_attempts

                    try:
                        selector_used, healed_diff = await self.healer.execute_with_healing(
                            runner=runner,
                            step_index=step_index,
                            action=planned,
                            timeout_ms=request.timeout_ms,
                        )
                        if self.healer.total_attempts > prior_attempts:
                            self.store.record_healing_attempt(succeeded=healed_diff is not None)
                    except Exception as step_exc:
                        if self.healer.total_attempts > prior_attempts:
                            self.store.record_healing_attempt(succeeded=False)
                        step_error = f"{type(step_exc).__name__}: {step_exc}"
                        logger.warning(
                            "Run %s failed at step %d: %s",
                            active_run_id,
                            step_index,
                            step_error,
                        )

                    if healed_diff is not None:
                        healed_selectors.append(healed_diff)
                        yield (
                            "SELECTOR_HEALED",
                            healed_diff.model_dump(mode="json", by_alias=True),
                        )

                    post_obs = await runner.observe(
                        step_index,
                        drain_telemetry=True,
                        screenshot_suffix="after",
                    )
                    current_observation = post_obs
                    step_duration_ms = round((time.perf_counter() - step_start_perf) * 1000.0, 2)

                    step_status = (
                        "failed"
                        if step_error
                        else ("healed" if healed_diff is not None else "passed")
                    )

                    step_record = StepRecord(
                        step_index=step_index,
                        planned_action=planned,
                        status=step_status,
                        selector_used=selector_used,
                        healed_diff=healed_diff,
                        screenshot_base64=post_obs.screenshot_base64,
                        screenshot_path=post_obs.screenshot_path,
                        screenshot_url=f"/api/runs/{active_run_id}/screenshots/{step_index}",
                        dom_element_count=len(post_obs.interactive_elements),
                        interactive_dom=(
                            post_obs.interactive_elements if request.include_dom_in_steps else []
                        ),
                        accessibility_tree=(
                            post_obs.accessibility_tree if request.include_dom_in_steps else ""
                        ),
                        console_errors=post_obs.console_errors,
                        network_errors=post_obs.network_errors,
                        har_entries=post_obs.har_entries,
                        duration_ms=step_duration_ms,
                        url=post_obs.url,
                        page_title=post_obs.title,
                        error_message=step_error,
                    )
                    steps.append(step_record)

                    # Persist incremental progress so GET /api/runs/:id works live during streaming
                    run_record.steps = steps
                    run_record.total_steps = len(steps)
                    run_record.healed_selectors = healed_selectors
                    run_record.console_errors = list(runner.all_console_errors)
                    run_record.network_errors = list(runner.all_network_errors)
                    run_record.har_summary = list(runner.all_har_entries)
                    self.store.save_run(run_record)

                    resolved_bbox = (
                        healed_diff.matched_element.bounding_box
                        if healed_diff is not None
                        else planned.expected_bbox
                    )

                    yield (
                        "step_completed",
                        {
                            "run_id": active_run_id,
                            "step_index": step_index,
                            "status": step_status,
                            "action": planned.action,
                            "selector_used": selector_used,
                            "value": planned.value,
                            "expected_text": planned.expected_text,
                            "reasoning": planned.reasoning,
                            "healed": healed_diff is not None,
                            "healed_diff": (
                                healed_diff.model_dump(mode="json", by_alias=True)
                                if healed_diff is not None
                                else None
                            ),
                            "bounding_box": (
                                resolved_bbox.model_dump(mode="json")
                                if resolved_bbox is not None
                                else None
                            ),
                            "viewport_width": request.viewport_width,
                            "viewport_height": request.viewport_height,
                            "confidence": planned.confidence,
                            "duration_ms": step_duration_ms,
                            "screenshot_url": step_record.screenshot_url,
                            "screenshot_base64": post_obs.screenshot_base64,
                            "console_errors": [
                                e.model_dump(mode="json") for e in post_obs.console_errors
                            ],
                            "network_errors": [
                                e.model_dump(mode="json") for e in post_obs.network_errors
                            ],
                            "error_message": step_error,
                        },
                    )

                    if step_error:
                        run_error = step_error
                        break

                if request.saved_steps is not None and run_error is None:
                    flow_completed = True
                elif not flow_completed and run_error is None:
                    # One final planner check in case max_steps coincided with completing the last clause
                    final_check = await self.planner.plan_next_action(
                        flow=request.flow,
                        observation=current_observation,
                        step_history=steps,
                    )
                    if final_check.action == "done":
                        flow_completed = True
                    else:
                        run_error = (
                            f"Reached max_steps={max_steps} before flow emitted 'done' "
                            f"(next pending action was '{final_check.action}')."
                        )

        except asyncio.CancelledError:
            run_error = "Run cancelled because client disconnected."
            self._finalize_run_record(
                run_record=run_record,
                runner=runner,
                steps=steps,
                healed_selectors=healed_selectors,
                runner_har_path=runner_har_path,
                started_perf=started_perf,
                flow_completed=False,
                run_error=run_error,
            )
            raise
        except Exception as fatal_exc:
            run_error = f"{type(fatal_exc).__name__}: {fatal_exc}"
            logger.exception("Fatal error during run %s", active_run_id)

        self._finalize_run_record(
            run_record=run_record,
            runner=runner,
            steps=steps,
            healed_selectors=healed_selectors,
            runner_har_path=runner_har_path,
            started_perf=started_perf,
            flow_completed=flow_completed,
            run_error=run_error,
        )

        terminal_event = "run_completed" if run_record.status == "passed" else "run_failed"
        yield (
            terminal_event,
            {
                "run_id": run_record.id,
                "status": run_record.status,
                "total_steps": run_record.total_steps,
                "healed_selectors_count": len(run_record.healed_selectors),
                "console_errors_count": len(run_record.console_errors),
                "network_errors_count": len(run_record.network_errors),
                "duration_ms": run_record.duration_ms,
                "summary": run_record.summary,
                "error": run_record.error,
                "detail_url": f"/api/runs/{run_record.id}",
            },
        )

    def _finalize_run_record(
        self,
        *,
        run_record: RunDetailResponse,
        runner: BrowserRunner,
        steps: list[StepRecord],
        healed_selectors: list[SelectorHealedDiff],
        runner_har_path: Optional[Path],
        started_perf: float,
        flow_completed: bool,
        run_error: Optional[str],
    ) -> None:
        total_duration_ms = round((time.perf_counter() - started_perf) * 1000.0, 2)
        passed = flow_completed and run_error is None

        run_record.status = "passed" if passed else "failed"
        run_record.completed_at = utc_now()
        run_record.duration_ms = total_duration_ms
        run_record.steps = steps
        run_record.total_steps = len(steps)
        run_record.healed_selectors = healed_selectors
        run_record.console_errors = list(runner.all_console_errors)
        run_record.network_errors = list(runner.all_network_errors)
        run_record.har_summary = list(runner.all_har_entries)

        if runner_har_path is not None and runner_har_path.exists():
            run_record.har_path = str(runner_har_path)
            run_record.har_url = f"/api/runs/{run_record.id}/har"

        run_record.generated_code = generate_playwright_code(
            url=run_record.url,
            flow=run_record.flow,
            steps=steps,
        )
        run_record.error = run_error
        if passed:
            run_record.summary = (
                f"Passed {len(steps)} step(s) in {total_duration_ms:.0f}ms "
                f"({len(healed_selectors)} selector(s) self-healed)."
            )
        else:
            run_record.summary = f"Failed after {len(steps)} step(s): {run_error or 'Unknown error'}"

        self.store.save_run(run_record)
        for hook in self._completion_hooks:
            try:
                hook(run_record)
            except Exception as hook_exc:
                logger.warning("Completion hook %r raised error: %s", hook, hook_exc)

    @staticmethod
    def _saved_step_to_planned(spec: SavedStepSpec) -> PlannedAction:
        return PlannedAction(
            action=spec.action,
            css_selector=spec.css_selector,
            value=spec.value,
            press_enter=spec.press_enter,
            expected_text=spec.expected_text,
            target_role=spec.target_role,
            target_text=spec.target_text,
            target_aria_label=spec.target_aria_label,
            expected_bbox=spec.expected_bbox,
            confidence=1.0,
            reasoning=spec.description or f"Executing saved step ({spec.action} on {spec.css_selector}).",
            planner_source="recorded_step",
        )
