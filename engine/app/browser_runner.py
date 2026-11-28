"""Playwright async Chromium runner with accessibility/DOM extraction and HAR/console capture."""

from __future__ import annotations

import asyncio
import base64
import logging
import sys
import time
from pathlib import Path
from typing import Any, Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Error as PlaywrightError,
    Page,
    Playwright,
    Request,
    Response,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from app.config import Settings, get_settings
from app.schemas import (
    BoundingBox,
    ConsoleErrorEntry,
    HarEntrySummary,
    InteractiveElement,
    NetworkErrorEntry,
    PlannedAction,
    StepObservation,
    utc_now,
)

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    try:
        if not isinstance(asyncio.get_event_loop_policy(), asyncio.WindowsProactorEventLoopPolicy):
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except Exception:  # pragma: no cover - defensive guard on custom event loop policies
        pass


_DOM_EXTRACTION_SCRIPT = """
(maxElements) => {
  const INTERACTIVE_TAGS = new Set([
    "a", "button", "input", "select", "textarea", "summary", "option"
  ]);
  const INTERACTIVE_ROLES = new Set([
    "button", "link", "textbox", "searchbox", "combobox", "listbox",
    "option", "checkbox", "radio", "switch", "tab", "menuitem",
    "menuitemcheckbox", "menuitemradio", "slider", "spinbutton"
  ]);
  const VERIFIABLE_ROLES = new Set([
    "status", "alert", "heading", "badge", "region", "dialog", "banner"
  ]);
  const LANDMARK_TAGS = {
    header: "banner",
    nav: "navigation",
    main: "main",
    aside: "complementary",
    footer: "contentinfo",
    form: "form",
    dialog: "dialog",
    section: "region"
  };

  function cleanText(raw) {
    if (!raw) return "";
    return String(raw).replace(/\\s+/g, " ").trim();
  }

  function cssEscapeIdent(val) {
    if (window.CSS && typeof window.CSS.escape === "function") {
      return window.CSS.escape(val);
    }
    return String(val).replace(/([ !"#$%&'()*+,./:;<=>?@[\\\\\\]^`{|}~])/g, "\\\\$1");
  }

  function cssAttrQuote(val) {
    return String(val).replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"');
  }

  function isUniqueMatch(selector, target) {
    try {
      const matches = document.querySelectorAll(selector);
      return matches.length === 1 && matches[0] === target;
    } catch (_) {
      return false;
    }
  }

  function buildUniqueSelector(el) {
    const tag = el.tagName.toLowerCase();

    const preferredAttrs = [
      "data-testid",
      "data-test",
      "data-qa",
      "data-cy",
      "id",
      "name",
      "aria-label",
      "placeholder"
    ];

    for (const attr of preferredAttrs) {
      const rawVal = el.getAttribute(attr);
      if (!rawVal || !rawVal.trim() || rawVal.length > 96) continue;
      if (attr === "id") {
        const idSel = "#" + cssEscapeIdent(rawVal.trim());
        if (isUniqueMatch(idSel, el)) return idSel;
      }
      const attrSel = `${tag}[${attr}="${cssAttrQuote(rawVal.trim())}"]`;
      if (isUniqueMatch(attrSel, el)) return attrSel;
    }

    if (tag === "a") {
      const href = el.getAttribute("href");
      if (href && href.length <= 100 && !href.startsWith("javascript:")) {
        const hrefSel = `a[href="${cssAttrQuote(href)}"]`;
        if (isUniqueMatch(hrefSel, el)) return hrefSel;
      }
    }

    const segments = [];
    let current = el;
    while (current && current.nodeType === Node.ELEMENT_NODE && current !== document.documentElement) {
      const curTag = current.tagName.toLowerCase();
      const curId = current.getAttribute("id");
      if (curId && curId.trim()) {
        const idPart = "#" + cssEscapeIdent(curId.trim());
        segments.unshift(idPart);
        const candidate = segments.join(" > ");
        if (isUniqueMatch(candidate, el)) return candidate;
      } else {
        const testId = current.getAttribute("data-testid") || current.getAttribute("data-test");
        if (testId && testId.trim()) {
          segments.unshift(`${curTag}[data-testid="${cssAttrQuote(testId.trim())}"]`);
          const candidate = segments.join(" > ");
          if (isUniqueMatch(candidate, el)) return candidate;
        } else {
          let nth = 1;
          let sib = current.previousElementSibling;
          while (sib) {
            if (sib.tagName === current.tagName) nth++;
            sib = sib.previousElementSibling;
          }
          let sameTagTotal = nth;
          let nextSib = current.nextElementSibling;
          while (nextSib) {
            if (nextSib.tagName === current.tagName) sameTagTotal++;
            nextSib = nextSib.nextElementSibling;
          }
          const step = sameTagTotal > 1 ? `${curTag}:nth-of-type(${nth})` : curTag;
          segments.unshift(step);
          const candidate = segments.join(" > ");
          if (isUniqueMatch(candidate, el)) return candidate;
        }
      }
      current = current.parentElement;
    }

    return segments.join(" > ") || tag;
  }

  function inferRole(el) {
    const explicit = cleanText(el.getAttribute("role")).toLowerCase();
    if (explicit) return explicit.split(" ")[0];

    const tag = el.tagName.toLowerCase();
    if (tag === "a" && el.hasAttribute("href")) return "link";
    if (tag === "button" || tag === "summary") return "button";
    if (tag === "textarea") return "textbox";
    if (tag === "select") return "combobox";
    if (tag === "option") return "option";
    if (/^h[1-6]$/.test(tag)) return "heading";
    if (tag === "img") return "img";
    if (tag === "input") {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (t === "button" || t === "submit" || t === "reset") return "button";
      if (t === "checkbox") return "checkbox";
      if (t === "radio") return "radio";
      if (t === "search") return "searchbox";
      if (t === "range") return "slider";
      if (t === "number") return "spinbutton";
      return "textbox";
    }
    if (el.hasAttribute("onclick") || el.getAttribute("tabindex") === "0") {
      return "button";
    }
    const hintStr = `${el.id || ""} ${el.className || ""} ${el.getAttribute("data-testid") || ""}`.toLowerCase();
    if (/badge|count|status|counter|pill|toast/.test(hintStr)) {
      return "status";
    }
    return "generic";
  }

  function resolveAriaLabel(el) {
    const direct = cleanText(el.getAttribute("aria-label"));
    if (direct) return direct;

    const labelledBy = cleanText(el.getAttribute("aria-labelledby"));
    if (labelledBy) {
      const parts = labelledBy
        .split(/\\s+/)
        .map((id) => {
          const ref = document.getElementById(id);
          return ref ? cleanText(ref.innerText || ref.textContent) : "";
        })
        .filter(Boolean);
      if (parts.length) return parts.join(" ");
    }

    if (el.id) {
      try {
        const assocLabel = document.querySelector(`label[for="${cssAttrQuote(el.id)}"]`);
        if (assocLabel) {
          const lblTxt = cleanText(assocLabel.innerText || assocLabel.textContent);
          if (lblTxt) return lblTxt;
        }
      } catch (_) {}
    }

    const parentLabel = el.closest("label");
    if (parentLabel) {
      const clone = parentLabel.cloneNode(true);
      clone.querySelectorAll("input, select, textarea").forEach((n) => n.remove());
      const lblTxt = cleanText(clone.textContent);
      if (lblTxt) return lblTxt;
    }

    const title = cleanText(el.getAttribute("title") || el.getAttribute("alt"));
    return title || null;
  }

  function findLandmark(el) {
    let cur = el.parentElement;
    while (cur && cur !== document.body) {
      const role = cleanText(cur.getAttribute("role")).toLowerCase();
      if (role) return role;
      const tag = cur.tagName.toLowerCase();
      if (LANDMARK_TAGS[tag]) return LANDMARK_TAGS[tag];
      cur = cur.parentElement;
    }
    return "page";
  }

  function isVisible(el, rect) {
    if (rect.width < 1 || rect.height < 1) return false;
    const style = window.getComputedStyle(el);
    if (!style) return false;
    if (style.display === "none" || style.visibility === "hidden") return false;
    if (parseFloat(style.opacity || "1") === 0) return false;
    return true;
  }

  function shouldInclude(el, role, text) {
    const tag = el.tagName.toLowerCase();
    if (tag === "input" && (el.getAttribute("type") || "").toLowerCase() === "hidden") {
      return false;
    }
    if (INTERACTIVE_TAGS.has(tag)) return true;
    if (INTERACTIVE_ROLES.has(role) || VERIFIABLE_ROLES.has(role)) return true;
    if (el.isContentEditable) return true;
    if (el.hasAttribute("onclick")) return true;
    const tabIndex = el.getAttribute("tabindex");
    if (tabIndex !== null && tabIndex !== "-1") return true;

    // Include compact leaf or explicit test-id/id elements so assertions on badges/counters/labels work.
    const hasAnchorAttr = Boolean(
      el.getAttribute("data-testid") ||
      el.getAttribute("data-test") ||
      el.getAttribute("data-qa") ||
      el.getAttribute("aria-live") ||
      el.id
    );
    const classId = `${el.id || ""} ${typeof el.className === "string" ? el.className : ""}`.toLowerCase();
    const semanticHint = /badge|cart|count|total|status|alert|toast|error|message|result|price|title/.test(classId);

    if ((hasAnchorAttr || semanticHint) && text && text.length <= 160 && el.children.length <= 3) {
      return true;
    }
    return false;
  }

  const allNodes = Array.from(document.querySelectorAll("*"));
  const results = [];
  let nextId = 1;

  for (const el of allNodes) {
    if (results.length >= maxElements) break;
    const rect = el.getBoundingClientRect();
    if (!isVisible(el, rect)) continue;

    const tag = el.tagName.toLowerCase();
    const role = inferRole(el);
    let text = "";
    if (tag === "input" || tag === "textarea") {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (t === "button" || t === "submit" || t === "reset") {
        text = cleanText(el.value || el.getAttribute("value") || "");
      } else {
        text = cleanText(el.value || "");
      }
    } else if (tag === "select") {
      const selected = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null;
      text = selected ? cleanText(selected.text) : cleanText(el.innerText);
    } else {
      text = cleanText(el.innerText || el.textContent || "");
    }

    if (!shouldInclude(el, role, text)) continue;

    const ariaLabel = resolveAriaLabel(el);
    const placeholder = cleanText(el.getAttribute("placeholder")) || null;
    const name = cleanText(el.getAttribute("name")) || null;
    const inputType = tag === "input" ? (el.getAttribute("type") || "text").toLowerCase() : null;
    const href = tag === "a" ? el.getAttribute("href") : null;
    const value = ("value" in el && el.value !== undefined && el.value !== null && tag !== "li")
      ? String(el.value)
      : null;
    const disabled = Boolean(el.disabled || el.getAttribute("aria-disabled") === "true");

    const attrs = {};
    for (const key of ["id", "class", "data-testid", "data-test", "data-qa", "type", "role", "aria-live"]) {
      const v = el.getAttribute(key);
      if (v && v.length <= 120) attrs[key] = v;
    }

    results.push({
      element_id: nextId++,
      tag,
      role,
      "aria-label": ariaLabel,
      text: text.slice(0, 240),
      placeholder,
      name,
      input_type: inputType,
      href,
      value: value !== null ? value.slice(0, 200) : null,
      disabled,
      visible: true,
      landmark: findLandmark(el),
      bounding_box: {
        x: Math.round(rect.x * 100) / 100,
        y: Math.round(rect.y * 100) / 100,
        width: Math.round(rect.width * 100) / 100,
        height: Math.round(rect.height * 100) / 100,
        center_x: Math.round((rect.x + rect.width / 2) * 100) / 100,
        center_y: Math.round((rect.y + rect.height / 2) * 100) / 100
      },
      css_selector: buildUniqueSelector(el),
      attributes: attrs
    });
  }

  return results;
}
"""


class BrowserRunner:
    """Manages an isolated async Chromium session, DOM/ARIA extraction, screenshots, and HAR/console telemetry."""

    def __init__(
        self,
        run_id: str,
        settings: Optional[Settings] = None,
        *,
        headless: Optional[bool] = None,
        viewport_width: Optional[int] = None,
        viewport_height: Optional[int] = None,
        record_har: bool = True,
    ) -> None:
        self.run_id = run_id
        self.settings = settings or get_settings()
        self.headless = self.settings.headless if headless is None else headless
        self.viewport_width = viewport_width or self.settings.default_viewport_width
        self.viewport_height = viewport_height or self.settings.default_viewport_height
        self.record_har = record_har

        self.run_artifacts_dir: Path = self.settings.artifacts_dir / "runs" / self.run_id
        self.run_artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.har_path: Optional[Path] = (
            self.run_artifacts_dir / "network.har" if self.record_har else None
        )

        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

        self.current_step_index: int = 0
        self._request_start_times: dict[int, tuple[float, Any]] = {}

        self.all_console_errors: list[ConsoleErrorEntry] = []
        self.all_network_errors: list[NetworkErrorEntry] = []
        self.all_har_entries: list[HarEntrySummary] = []

        self._step_console_buffer: list[ConsoleErrorEntry] = []
        self._step_network_buffer: list[NetworkErrorEntry] = []
        self._step_har_buffer: list[HarEntrySummary] = []

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("BrowserRunner has not been started. Use 'async with BrowserRunner(...)'.")
        return self._page

    async def __aenter__(self) -> "BrowserRunner":
        await self.start()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def start(self) -> None:
        """Launch headless/headed Chromium and attach console & network telemetry hooks."""
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check"],
        )

        context_kwargs: dict[str, Any] = {
            "viewport": {"width": self.viewport_width, "height": self.viewport_height},
            "ignore_https_errors": True,
        }
        if self.record_har and self.har_path is not None:
            context_kwargs["record_har_path"] = str(self.har_path)
            context_kwargs["record_har_content"] = "omit"

        self._context = await self._browser.new_context(**context_kwargs)
        self._page = await self._context.new_page()

        self._page.on("console", self._on_console)
        self._page.on("pageerror", self._on_page_error)
        self._page.on("request", self._on_request)
        self._page.on("response", self._on_response)
        self._page.on("requestfailed", self._on_request_failed)

    async def close(self) -> None:
        """Close context first (flushing Playwright's .har file to disk), then browser and Playwright."""
        try:
            if self._context is not None:
                await self._context.close()
                self._context = None
        except Exception as exc:  # pragma: no cover
            logger.warning("Error closing Playwright context for run %s: %s", self.run_id, exc)
        finally:
            if self._browser is not None:
                try:
                    await self._browser.close()
                except Exception:  # pragma: no cover
                    pass
                self._browser = None
            if self._playwright is not None:
                try:
                    await self._playwright.stop()
                except Exception:  # pragma: no cover
                    pass
                self._playwright = None

    def set_step_index(self, step_index: int) -> None:
        """Advance active step index for tagging console and network events."""
        self.current_step_index = step_index

    def _on_console(self, msg: ConsoleMessage) -> None:
        msg_type = (msg.type or "").lower()
        if msg_type != "error":
            return
        location = msg.location or {}
        entry = ConsoleErrorEntry(
            timestamp=utc_now(),
            level="error",
            text=msg.text,
            source_url=location.get("url") or None,
            line_number=location.get("lineNumber"),
            step_index=self.current_step_index,
        )
        self.all_console_errors.append(entry)
        self._step_console_buffer.append(entry)

    def _on_page_error(self, error: Any) -> None:
        entry = ConsoleErrorEntry(
            timestamp=utc_now(),
            level="pageerror",
            text=str(error),
            step_index=self.current_step_index,
        )
        self.all_console_errors.append(entry)
        self._step_console_buffer.append(entry)

    def _on_request(self, request: Request) -> None:
        self._request_start_times[id(request)] = (time.perf_counter(), utc_now())

    def _on_response(self, response: Response) -> None:
        request = response.request
        start_perf, started_at = self._request_start_times.pop(
            id(request), (time.perf_counter(), utc_now())
        )
        elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        status = response.status
        headers = response.headers or {}

        har_entry = HarEntrySummary(
            started_date_time=started_at,
            method=request.method,
            url=request.url,
            status=status,
            status_text=response.status_text or "",
            mime_type=headers.get("content-type"),
            resource_type=request.resource_type,
            time_ms=elapsed_ms,
            failed=status >= 400,
            step_index=self.current_step_index,
        )
        self.all_har_entries.append(har_entry)
        self._step_har_buffer.append(har_entry)

        if status >= 400:
            net_err = NetworkErrorEntry(
                timestamp=utc_now(),
                method=request.method,
                url=request.url,
                status=status,
                failure_text=f"HTTP {status} {response.status_text}".strip(),
                resource_type=request.resource_type,
                duration_ms=elapsed_ms,
                step_index=self.current_step_index,
            )
            self.all_network_errors.append(net_err)
            self._step_network_buffer.append(net_err)

    def _on_request_failed(self, request: Request) -> None:
        start_perf, started_at = self._request_start_times.pop(
            id(request), (time.perf_counter(), utc_now())
        )
        elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        failure = request.failure
        failure_text = (
            failure.get("errorText") if isinstance(failure, dict) else str(failure or "Request failed")
        )

        har_entry = HarEntrySummary(
            started_date_time=started_at,
            method=request.method,
            url=request.url,
            status=None,
            mime_type=None,
            resource_type=request.resource_type,
            time_ms=elapsed_ms,
            failed=True,
            failure_text=failure_text,
            step_index=self.current_step_index,
        )
        self.all_har_entries.append(har_entry)
        self._step_har_buffer.append(har_entry)

        net_err = NetworkErrorEntry(
            timestamp=utc_now(),
            method=request.method,
            url=request.url,
            status=None,
            failure_text=failure_text,
            resource_type=request.resource_type,
            duration_ms=elapsed_ms,
            step_index=self.current_step_index,
        )
        self.all_network_errors.append(net_err)
        self._step_network_buffer.append(net_err)

    def drain_step_telemetry(
        self,
    ) -> tuple[list[ConsoleErrorEntry], list[NetworkErrorEntry], list[HarEntrySummary]]:
        """Pop and return console errors, network errors, and HAR entries accumulated during the current step."""
        console_batch = list(self._step_console_buffer)
        network_batch = list(self._step_network_buffer)
        har_batch = list(self._step_har_buffer)
        self._step_console_buffer.clear()
        self._step_network_buffer.clear()
        self._step_har_buffer.clear()
        return console_batch, network_batch, har_batch

    async def navigate(self, url: str, timeout_ms: Optional[int] = None) -> None:
        """Load target URL and wait for initial DOM readiness."""
        nav_timeout = timeout_ms or self.settings.navigation_timeout_ms
        resolved_url = self._rewrite_docker_localhost_url(url)
        await self.page.goto(resolved_url, wait_until="domcontentloaded", timeout=nav_timeout)
        try:
            await self.page.wait_for_load_state("networkidle", timeout=2000)
        except PlaywrightTimeoutError:
            # Pages with streaming sockets or polling may never hit networkidle; proceed safely.
            pass

    def _rewrite_docker_localhost_url(self, url: str) -> str:
        """Map host localhost:3000 URLs to the internal Docker Compose dashboard service if configured."""
        internal_base = (self.settings.dashboard_internal_url or "").strip().rstrip("/")
        if not internal_base:
            return url
        for prefix in ("http://localhost:3000", "http://127.0.0.1:3000"):
            if url.startswith(prefix):
                return f"{internal_base}{url[len(prefix):]}"
        return url

    async def extract_dom_and_accessibility(
        self,
        max_elements: Optional[int] = None,
    ) -> tuple[list[InteractiveElement], str]:
        """Extract interactive/semantic DOM elements and a clean ARIA accessibility tree."""
        limit = max_elements or self.settings.max_dom_elements
        raw_nodes: list[dict[str, Any]] = await self.page.evaluate(_DOM_EXTRACTION_SCRIPT, limit)
        elements = [InteractiveElement.model_validate(item) for item in raw_nodes]

        aria_snapshot = ""
        body_locator = self.page.locator("body")
        if hasattr(body_locator, "aria_snapshot"):
            try:
                aria_snapshot = (await body_locator.aria_snapshot(timeout=2000)) or ""
            except PlaywrightError:
                aria_snapshot = ""

        synthesized_tree = self._synthesize_accessibility_tree(elements)
        if aria_snapshot:
            combined_tree = f"{aria_snapshot.strip()}\n\n# Interactive Grounding Map\n{synthesized_tree}"
        else:
            combined_tree = synthesized_tree

        return elements, combined_tree

    @staticmethod
    def _synthesize_accessibility_tree(elements: list[InteractiveElement]) -> str:
        """Format extracted DOM elements into a clean landmark-grouped accessibility outline."""
        if not elements:
            return "(empty document)"

        by_landmark: dict[str, list[InteractiveElement]] = {}
        for el in elements:
            landmark = el.landmark or "page"
            by_landmark.setdefault(landmark, []).append(el)

        lines: list[str] = []
        for landmark, items in by_landmark.items():
            lines.append(f"[{landmark}]")
            for el in items:
                label_part = f' aria-label="{el.aria_label}"' if el.aria_label else ""
                text_part = f' text="{el.text}"' if el.text else ""
                placeholder_part = f' placeholder="{el.placeholder}"' if el.placeholder else ""
                bbox = el.bounding_box
                lines.append(
                    f"  - [{el.element_id}] {el.role}{label_part}{text_part}{placeholder_part} "
                    f"@ ({int(bbox.x)},{int(bbox.y)} {int(bbox.width)}x{int(bbox.height)}) "
                    f"selector=`{el.css_selector}`"
                )
        return "\n".join(lines)

    async def capture_screenshot(self, step_index: int, suffix: str = "after") -> tuple[str, str]:
        """Capture viewport PNG screenshot, persist to artifacts dir, and return (base64_png, file_path)."""
        filename = f"step_{step_index:02d}_{suffix}.png"
        file_path = self.run_artifacts_dir / filename
        png_bytes = await self.page.screenshot(path=str(file_path), type="png", full_page=False)
        encoded = base64.b64encode(png_bytes).decode("ascii")
        return encoded, str(file_path)

    async def observe(
        self,
        step_index: int,
        *,
        drain_telemetry: bool = False,
        screenshot_suffix: str = "state",
    ) -> StepObservation:
        """Capture full browser state (DOM + accessibility tree + screenshot + optional step telemetry)."""
        elements, aria_tree = await self.extract_dom_and_accessibility()
        screenshot_b64, screenshot_path = await self.capture_screenshot(
            step_index, suffix=screenshot_suffix
        )
        try:
            title = await self.page.title()
        except PlaywrightError:
            title = ""

        if drain_telemetry:
            console_errs, net_errs, har_items = self.drain_step_telemetry()
        else:
            console_errs = list(self._step_console_buffer)
            net_errs = list(self._step_network_buffer)
            har_items = list(self._step_har_buffer)

        return StepObservation(
            url=self.page.url,
            title=title,
            viewport_width=self.viewport_width,
            viewport_height=self.viewport_height,
            interactive_elements=elements,
            accessibility_tree=aria_tree,
            screenshot_base64=screenshot_b64,
            screenshot_path=screenshot_path,
            console_errors=console_errs,
            network_errors=net_errs,
            har_entries=har_items,
        )

    async def execute_action(self, action: PlannedAction, timeout_ms: Optional[int] = None) -> None:
        """Execute a structured action (`click`, `type`, `assert_visible`, `done`) on the active page.

        Raises `PlaywrightTimeoutError` if the target CSS selector cannot be resolved/visible within
        `timeout_ms`, enabling upstream `SelfHealer` recovery.
        """
        if action.action == "done":
            return

        effective_timeout = timeout_ms or self.settings.default_timeout_ms
        selector = (action.css_selector or "").strip()
        if not selector:
            raise PlaywrightTimeoutError(f"Action '{action.action}' missing css_selector.")

        locator = self.page.locator(selector).first

        if action.action == "click":
            await locator.wait_for(state="visible", timeout=effective_timeout)
            await locator.scroll_into_view_if_needed(timeout=effective_timeout)
            await locator.click(timeout=effective_timeout)
            await self._settle_after_interaction()
            return

        if action.action == "type":
            await locator.wait_for(state="visible", timeout=effective_timeout)
            await locator.scroll_into_view_if_needed(timeout=effective_timeout)
            await locator.fill(action.value or "", timeout=effective_timeout)
            if action.press_enter:
                await locator.press("Enter", timeout=effective_timeout)
            await self._settle_after_interaction()
            return

        if action.action == "assert_visible":
            await locator.wait_for(state="visible", timeout=effective_timeout)
            expected = (action.expected_text or "").strip()
            if expected:
                deadline = time.perf_counter() + (effective_timeout / 1000.0)
                expected_lower = expected.lower()
                last_observed = ""
                while True:
                    inner = (await locator.inner_text(timeout=effective_timeout)).strip()
                    aria = (await locator.get_attribute("aria-label", timeout=effective_timeout)) or ""
                    input_val = ""
                    try:
                        input_val = await locator.input_value(timeout=300)
                    except PlaywrightError:
                        pass
                    combined = " ".join(part for part in (inner, aria, input_val) if part).strip()
                    last_observed = combined
                    if expected_lower in combined.lower():
                        break
                    if time.perf_counter() >= deadline:
                        raise AssertionError(
                            f"Element '{selector}' is visible, but expected text '{expected}' "
                            f"was not found in actual content '{last_observed}'."
                        )
                    await asyncio.sleep(0.1)
            return

        raise ValueError(f"Unsupported action type: {action.action}")

    async def _settle_after_interaction(self) -> None:
        """Allow short DOM/microtask/navigation settle after clicks and text entry."""
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=1500)
        except PlaywrightTimeoutError:
            pass
        if self.settings.settle_delay_ms > 0:
            await asyncio.sleep(self.settings.settle_delay_ms / 1000.0)
