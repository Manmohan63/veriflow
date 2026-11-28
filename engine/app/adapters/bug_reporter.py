"""DevTools / Issue Tracker Track adapter: structured GitHub Issue & Jira bug payload generator."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.codegen import generate_playwright_code
from app.config import Settings, get_settings
from app.schemas import RunDetailResponse
from app.store import RunStore


class GitHubIssuePayload(BaseModel):
    """GitHub REST API (`POST /repos/{owner}/{repo}/issues`) compatible issue payload."""

    title: str
    body: str
    labels: list[str] = Field(default_factory=list)


class JiraIssuePayload(BaseModel):
    """Jira REST API (`POST /rest/api/2/issue`) compatible payload + markdown description."""

    fields: dict[str, Any]
    markdown_description: str


class BugReportBundle(BaseModel):
    """Unified bug report containing GitHub Issue & Jira payloads, diagnostics, and regression code."""

    run_id: str
    title: str
    severity: Literal["Critical", "High", "Medium", "Low"]
    priority: Literal["Highest", "High", "Medium", "Low"]
    run_status: str
    reproduction_steps: list[str]
    failed_network_requests: list[dict[str, Any]]
    console_stack_traces: list[dict[str, Any]]
    healed_selectors: list[dict[str, Any]]
    playwright_python: str
    playwright_typescript: str
    github_issue: GitHubIssuePayload
    jira_issue: JiraIssuePayload


class BugReporterAdapter:
    """Generates structured Jira and GitHub Issue markdown/JSON payloads from VeriFlow runs."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def build_report(self, run: RunDetailResponse) -> BugReportBundle:
        """Transform a `RunDetailResponse` into ready-to-file GitHub and Jira bug reports."""
        code = run.generated_code
        if not code.python.strip() or not code.typescript.strip():
            code = generate_playwright_code(url=run.url, flow=run.flow, steps=run.steps)

        severity, priority = self._classify_severity(run)
        title = self._build_title(run, severity)
        repro_steps = self._build_reproduction_steps(run)
        network_failures = self._extract_failed_network_entries(run)
        console_traces = self._extract_console_traces(run)
        healed = [
            {
                "step_index": h.step_index,
                "action": h.action,
                "old_selector": h.old_selector,
                "new_selector": h.new_selector,
                "confidence": h.confidence,
            }
            for h in run.healed_selectors
        ]

        labels = ["veriflow-qa", "automated-e2e"]
        if run.status == "failed":
            labels.append("bug")
            labels.append("e2e-regression")
        if network_failures:
            labels.append("network-failure")
        if console_traces:
            labels.append("console-error")
        if healed:
            labels.append("selector-drift")

        markdown_body = self._render_markdown_report(
            run=run,
            severity=severity,
            priority=priority,
            repro_steps=repro_steps,
            network_failures=network_failures,
            console_traces=console_traces,
            healed=healed,
            py_code=code.python,
            ts_code=code.typescript,
        )

        github_payload = GitHubIssuePayload(
            title=title,
            body=markdown_body,
            labels=labels,
        )

        jira_fields: dict[str, Any] = {
            "project": {"key": self.settings.jira_project_key},
            "summary": title,
            "description": markdown_body,
            "issuetype": {"name": "Bug"},
            "priority": {"name": priority},
            "labels": labels,
        }
        jira_payload = JiraIssuePayload(
            fields=jira_fields,
            markdown_description=markdown_body,
        )

        return BugReportBundle(
            run_id=run.id,
            title=title,
            severity=severity,
            priority=priority,
            run_status=run.status,
            reproduction_steps=repro_steps,
            failed_network_requests=network_failures,
            console_stack_traces=console_traces,
            healed_selectors=healed,
            playwright_python=code.python,
            playwright_typescript=code.typescript,
            github_issue=github_payload,
            jira_issue=jira_payload,
        )

    @staticmethod
    def _classify_severity(
        run: RunDetailResponse,
    ) -> tuple[Literal["Critical", "High", "Medium", "Low"], Literal["Highest", "High", "Medium", "Low"]]:
        has_5xx = any((err.status or 0) >= 500 or err.status is None for err in run.network_errors)
        has_pageerror = any(err.level == "pageerror" for err in run.console_errors)

        if run.status == "failed" and (has_5xx or has_pageerror):
            return "Critical", "Highest"
        if run.status == "failed":
            return "High", "High"
        if has_5xx or has_pageerror:
            return "Medium", "Medium"
        if run.console_errors or run.network_errors or run.healed_selectors:
            return "Low", "Low"
        return "Low", "Low"

    @staticmethod
    def _build_title(run: RunDetailResponse, severity: str) -> str:
        flow_short = run.flow if len(run.flow) <= 72 else f"{run.flow[:69]}..."
        if run.status == "failed":
            return f"[{severity}] E2E Flow Failure: {flow_short}"
        if run.network_errors or run.console_errors:
            return f"[QA Telemetry Alert] Runtime Console/Network Errors during: {flow_short}"
        return f"[QA Regression Report] {flow_short}"

    @staticmethod
    def _build_reproduction_steps(run: RunDetailResponse) -> list[str]:
        steps_out: list[str] = [f"1. Navigate Chromium browser to `{run.url}`."]
        for idx, step in enumerate(run.steps, start=2):
            act = step.planned_action
            selector = step.selector_used or act.css_selector or "<unresolved>"

            if act.action == "type":
                enter_note = " and press `Enter`" if act.press_enter else ""
                desc = f"{idx}. Type `{act.value or ''}` into `{selector}`{enter_note}."
            elif act.action == "click":
                desc = f"{idx}. Click `{selector}`"
                if act.target_text:
                    desc += f" ({act.target_text!r})"
                desc += "."
            elif act.action == "assert_visible":
                exp = f" containing text `{act.expected_text}`" if act.expected_text else ""
                desc = f"{idx}. Verify `{selector}` is visible{exp}."
            else:
                desc = f"{idx}. Complete flow (`{act.action}`)."

            if step.healed_diff is not None:
                desc += (
                    f" *(SELECTOR_HEALED: `{step.healed_diff.old_selector}` -> "
                    f"`{step.healed_diff.new_selector}`, confidence={step.healed_diff.confidence:.2f})*"
                )
            if step.status == "failed" and step.error_message:
                desc += f" -> **FAILED**: `{step.error_message}`"
            steps_out.append(desc)
        return steps_out

    @staticmethod
    def _extract_failed_network_entries(run: RunDetailResponse) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for net in run.network_errors:
            entries.append(
                {
                    "step_index": net.step_index,
                    "method": net.method,
                    "url": net.url,
                    "status_code": net.status,
                    "failure_text": net.failure_text or "HTTP error",
                    "resource_type": net.resource_type,
                    "duration_ms": net.duration_ms,
                }
            )
        return entries

    @staticmethod
    def _extract_console_traces(run: RunDetailResponse) -> list[dict[str, Any]]:
        traces: list[dict[str, Any]] = []
        for err in run.console_errors:
            loc = ""
            if err.source_url:
                loc = (
                    f"{err.source_url}:{err.line_number}"
                    if err.line_number is not None
                    else err.source_url
                )
            traces.append(
                {
                    "step_index": err.step_index,
                    "level": err.level,
                    "message": err.text,
                    "location": loc or None,
                }
            )
        return traces

    @staticmethod
    def _render_markdown_report(
        *,
        run: RunDetailResponse,
        severity: str,
        priority: str,
        repro_steps: list[str],
        network_failures: list[dict[str, Any]],
        console_traces: list[dict[str, Any]],
        healed: list[dict[str, Any]],
        py_code: str,
        ts_code: str,
    ) -> str:
        lines: list[str] = [
            "## Summary",
            f"- **Run ID**: `{run.id}`",
            f"- **Target URL**: `{run.url}`",
            f"- **User Flow**: {run.flow}",
            f"- **Status**: `{run.status.upper()}`",
            f"- **Severity / Priority**: `{severity}` / `{priority}`",
            f"- **Planner Mode**: `{run.planner_mode}`",
            f"- **Duration**: `{run.duration_ms:.0f} ms`",
        ]
        if run.error:
            lines.append(f"- **Failure Reason**: `{run.error}`")

        lines.extend(["", "## Steps to Reproduce", *repro_steps])

        lines.extend(["", "## Failed Network Requests"])
        if network_failures:
            lines.extend(
                [
                    "| Step | Method | Status Code | Resource | URL | Failure Details |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- |",
                ]
            )
            for nf in network_failures:
                code_str = str(nf["status_code"]) if nf["status_code"] is not None else "ERR_FAILED"
                lines.append(
                    f"| {nf['step_index']} | `{nf['method']}` | `{code_str}` | "
                    f"`{nf['resource_type']}` | `{nf['url']}` | {nf['failure_text']} |"
                )
        else:
            lines.append("_No failed network requests or HTTP >= 400 status codes recorded._")

        lines.extend(["", "## Console Errors & Stack Traces"])
        if console_traces:
            lines.append("```text")
            for trace in console_traces:
                loc_suffix = f" ({trace['location']})" if trace.get("location") else ""
                lines.append(
                    f"[Step {trace['step_index']}] [{trace['level'].upper()}]{loc_suffix} {trace['message']}"
                )
            lines.append("```")
        else:
            lines.append("_No browser console errors or uncaught exceptions recorded._")

        if healed:
            lines.extend(["", "## Self-Healed Selector Drift (`SELECTOR_HEALED`)"])
            for h in healed:
                lines.append(
                    f"- **Step {h['step_index']} ({h['action']})**: "
                    f"`{h['old_selector']}` -> `{h['new_selector']}` (confidence `{h['confidence']:.2f}`)"
                )

        lines.extend(
            [
                "",
                "## Auto-Generated Playwright Regression Test (TypeScript)",
                "```typescript",
                ts_code.strip(),
                "```",
                "",
                "## Auto-Generated Playwright Regression Test (Python)",
                "```python",
                py_code.strip(),
                "```",
                "",
            ]
        )
        return "\n".join(lines)


def create_bug_reporter_router(
    bug_reporter: BugReporterAdapter,
    store: RunStore,
) -> APIRouter:
    """FastAPI router exposing structured Jira & GitHub Issue payload generation for runs."""
    router = APIRouter(tags=["adapter:bug-reporter"])

    @router.get(
        "/api/runs/{run_id}/bug-report",
        response_model=BugReportBundle,
        summary="Generate structured GitHub Issue & Jira markdown payloads for a test run",
    )
    @router.post(
        "/api/adapters/bug-report/{run_id}",
        response_model=BugReportBundle,
        summary="Generate structured GitHub Issue & Jira markdown payloads for a test run",
    )
    async def get_or_create_bug_report(run_id: str) -> BugReportBundle:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Run '{run_id}' not found.",
            )
        return bug_reporter.build_report(run)

    return router
