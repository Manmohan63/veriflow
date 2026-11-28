"""Pydantic data models for VeriFlow browser telemetry, planning, self-healing, and API I/O."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

ActionType = Literal["click", "type", "assert_visible", "done"]
RunStatus = Literal["queued", "running", "passed", "failed"]
StepStatus = Literal["passed", "healed", "failed"]
PlannerSource = Literal["gemini-2.5-flash", "heuristic_fallback", "recorded_step"]


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class BoundingBox(BaseModel):
    """Element viewport geometry in CSS pixels."""

    model_config = ConfigDict(populate_by_name=True)

    x: float
    y: float
    width: float
    height: float
    center_x: float = 0.0
    center_y: float = 0.0

    @model_validator(mode="after")
    def _compute_center(self) -> "BoundingBox":
        if self.center_x == 0.0 and (self.x != 0.0 or self.width != 0.0):
            self.center_x = round(self.x + self.width / 2.0, 2)
        if self.center_y == 0.0 and (self.y != 0.0 or self.height != 0.0):
            self.center_y = round(self.y + self.height / 2.0, 2)
        return self


class InteractiveElement(BaseModel):
    """Interactive or verifiable semantic DOM node extracted from the live page."""

    model_config = ConfigDict(populate_by_name=True)

    element_id: int
    tag: str
    role: str
    aria_label: Optional[str] = Field(
        default=None,
        serialization_alias="aria-label",
        validation_alias=AliasChoices("aria_label", "aria-label"),
    )
    text: str = ""
    placeholder: Optional[str] = None
    name: Optional[str] = None
    input_type: Optional[str] = None
    href: Optional[str] = None
    value: Optional[str] = None
    disabled: bool = False
    visible: bool = True
    landmark: Optional[str] = None
    bounding_box: BoundingBox
    css_selector: str
    attributes: dict[str, str] = Field(default_factory=dict)


class ConsoleErrorEntry(BaseModel):
    """Browser console error or uncaught page exception captured during a step."""

    timestamp: datetime = Field(default_factory=utc_now)
    level: Literal["error", "pageerror", "warning"] = "error"
    text: str
    source_url: Optional[str] = None
    line_number: Optional[int] = None
    step_index: int = 0


class NetworkErrorEntry(BaseModel):
    """Failed network request or HTTP >= 400 response observed during a step."""

    timestamp: datetime = Field(default_factory=utc_now)
    method: str
    url: str
    status: Optional[int] = None
    failure_text: Optional[str] = None
    resource_type: str = "other"
    duration_ms: Optional[float] = None
    step_index: int = 0


class HarEntrySummary(BaseModel):
    """Compact per-request HAR entry captured at each step."""

    started_date_time: datetime = Field(default_factory=utc_now)
    method: str
    url: str
    status: Optional[int] = None
    status_text: str = ""
    mime_type: Optional[str] = None
    resource_type: str = "other"
    time_ms: float = 0.0
    failed: bool = False
    failure_text: Optional[str] = None
    step_index: int = 0


class StepObservation(BaseModel):
    """Complete browser state snapshot extracted before/after executing a step."""

    model_config = ConfigDict(populate_by_name=True)

    url: str
    title: str
    viewport_width: int
    viewport_height: int
    interactive_elements: list[InteractiveElement] = Field(default_factory=list)
    accessibility_tree: str = ""
    screenshot_base64: str = ""
    screenshot_path: Optional[str] = None
    console_errors: list[ConsoleErrorEntry] = Field(default_factory=list)
    network_errors: list[NetworkErrorEntry] = Field(default_factory=list)
    har_entries: list[HarEntrySummary] = Field(default_factory=list)
    captured_at: datetime = Field(default_factory=utc_now)


class PlannedAction(BaseModel):
    """Next structured browser action produced by the multimodal or heuristic planner."""

    model_config = ConfigDict(populate_by_name=True)

    action: ActionType
    css_selector: Optional[str] = None
    element_id: Optional[int] = None
    value: Optional[str] = None
    press_enter: bool = False
    expected_text: Optional[str] = None
    target_role: Optional[str] = None
    target_text: Optional[str] = None
    target_aria_label: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("target_aria_label", "target_aria-label", "aria-label"),
    )
    expected_bbox: Optional[BoundingBox] = None
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    reasoning: str = ""
    planner_source: PlannerSource = "gemini-2.5-flash"

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, value: Any) -> float:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return 0.5
        return max(0.0, min(1.0, round(numeric, 4)))


class SavedStepSpec(BaseModel):
    """Optional pre-recorded step with a saved CSS/ID selector for regression replay & self-healing."""

    model_config = ConfigDict(populate_by_name=True)

    action: ActionType
    css_selector: Optional[str] = None
    value: Optional[str] = None
    press_enter: bool = False
    expected_text: Optional[str] = None
    target_role: Optional[str] = None
    target_text: Optional[str] = None
    target_aria_label: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("target_aria_label", "target_aria-label", "aria-label"),
    )
    expected_bbox: Optional[BoundingBox] = None
    description: Optional[str] = None


class SelectorHealedDiff(BaseModel):
    """Diff record emitted when SelfHealer recovers a broken/timed-out selector."""

    model_config = ConfigDict(populate_by_name=True)

    event: Literal["SELECTOR_HEALED"] = "SELECTOR_HEALED"
    step_index: int
    action: ActionType
    old_selector: str
    new_selector: str
    confidence: float = Field(ge=0.0, le=1.0)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    matched_element: InteractiveElement
    reason: str
    timestamp: datetime = Field(default_factory=utc_now)


class StepRecord(BaseModel):
    """Full audit record of an executed step within a test run."""

    model_config = ConfigDict(populate_by_name=True)

    step_index: int
    planned_action: PlannedAction
    status: StepStatus
    selector_used: Optional[str] = None
    healed_diff: Optional[SelectorHealedDiff] = None
    screenshot_base64: str = ""
    screenshot_path: Optional[str] = None
    screenshot_url: Optional[str] = None
    dom_element_count: int = 0
    interactive_dom: list[InteractiveElement] = Field(default_factory=list)
    accessibility_tree: str = ""
    console_errors: list[ConsoleErrorEntry] = Field(default_factory=list)
    network_errors: list[NetworkErrorEntry] = Field(default_factory=list)
    har_entries: list[HarEntrySummary] = Field(default_factory=list)
    duration_ms: float = 0.0
    url: str = ""
    page_title: str = ""
    error_message: Optional[str] = None
    timestamp: datetime = Field(default_factory=utc_now)


class GeneratedCode(BaseModel):
    """Exportable Playwright test scripts generated from the executed (and healed) run."""

    python: str
    typescript: str


class RunCreateRequest(BaseModel):
    """Request payload for POST /api/runs."""

    model_config = ConfigDict(populate_by_name=True)

    url: str = Field(..., min_length=4, description="Target URL to open in Chromium (http/https/data/file).")
    flow: str = Field(
        ...,
        min_length=1,
        description="Plain-English E2E user flow to execute and verify.",
    )
    saved_steps: Optional[list[SavedStepSpec]] = Field(
        default=None,
        description="Optional saved baseline steps; broken selectors will be self-healed automatically.",
    )
    max_steps: int = Field(default=15, ge=1, le=50)
    headless: Optional[bool] = Field(default=None)
    timeout_ms: int = Field(default=4000, ge=250, le=60000)
    viewport_width: int = Field(default=1280, ge=320, le=3840)
    viewport_height: int = Field(default=800, ge=240, le=2160)
    record_har: bool = Field(default=True)
    include_dom_in_steps: bool = Field(default=False)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        cleaned = value.strip()
        allowed_schemes = ("http://", "https://", "data:", "about:")
        if not cleaned.lower().startswith(allowed_schemes):
            raise ValueError("url must start with http://, https://, data:, or about:")
        return cleaned


class RunDetailResponse(BaseModel):
    """Full run details returned by GET /api/runs/{id}."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    url: str
    flow: str
    status: RunStatus
    planner_mode: PlannerSource
    created_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: float = 0.0
    total_steps: int = 0
    steps: list[StepRecord] = Field(default_factory=list)
    healed_selectors: list[SelectorHealedDiff] = Field(default_factory=list)
    console_errors: list[ConsoleErrorEntry] = Field(default_factory=list)
    network_errors: list[NetworkErrorEntry] = Field(default_factory=list)
    har_path: Optional[str] = None
    har_url: Optional[str] = None
    har_summary: list[HarEntrySummary] = Field(default_factory=list)
    generated_code: GeneratedCode
    summary: str = ""
    error: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunSummaryItem(BaseModel):
    """Lightweight run summary for listing runs."""

    id: str
    url: str
    flow: str
    status: RunStatus
    planner_mode: PlannerSource
    created_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: float = 0.0
    total_steps: int = 0
    healed_count: int = 0
    console_error_count: int = 0
    network_error_count: int = 0


class MetricsResponse(BaseModel):
    """Service-wide QA, execution, and self-healing telemetry returned by GET /api/metrics."""

    total_runs: int = 0
    passed_runs: int = 0
    failed_runs: int = 0
    running_runs: int = 0
    pass_rate: float = 0.0
    total_steps_executed: int = 0
    total_healing_attempts: int = 0
    total_selectors_healed: int = 0
    self_healing_success_rate: float = 0.0
    avg_run_duration_ms: float = 0.0
    avg_step_confidence: float = 0.0
    total_console_errors: int = 0
    total_network_errors: int = 0
    planner_usage: dict[str, int] = Field(default_factory=dict)
    recent_healed_diffs: list[SelectorHealedDiff] = Field(default_factory=list)
