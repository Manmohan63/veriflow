"""Multimodal Gemini 2.5 Flash planner with deterministic heuristic selector fallback."""

from __future__ import annotations

import base64
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from app.config import Settings, get_settings
from app.schemas import (
    ActionType,
    InteractiveElement,
    PlannedAction,
    PlannerSource,
    StepObservation,
    StepRecord,
)

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "to",
        "for",
        "into",
        "in",
        "on",
        "at",
        "of",
        "by",
        "with",
        "from",
        "that",
        "this",
        "it",
        "is",
        "are",
        "be",
        "has",
        "have",
        "updates",
        "update",
        "updated",
        "shows",
        "shown",
        "displays",
        "displayed",
        "visible",
        "present",
        "appears",
        "element",
        "button",
        "field",
        "input",
        "box",
        "link",
        "item",
        "result",
        "results",
        "page",
        "should",
        "equals",
        "equal",
        "contains",
        "text",
        "value",
    }
)

_ORDINAL_MAP: dict[str, int] = {
    "first": 0,
    "1st": 0,
    "second": 1,
    "2nd": 1,
    "third": 2,
    "3rd": 2,
    "fourth": 3,
    "4th": 3,
    "last": -1,
}

_CLAUSE_SPLIT_PATTERN = re.compile(
    r"(?:\s*;\s*|\s*\.\s+(?=[A-Za-z])|\s*,\s*(?:and\s+then|then|and)\s+|\s+(?:and\s+then|then)\s+|"
    r"\s*,\s*(?=(?:search|find|type|enter|fill|input|write|click|press|tap|select|open|add|remove|delete|submit|login|sign|verify|assert|check|ensure|confirm|expect)\b)|"
    r"\s+and\s+(?=(?:search|find|type|enter|fill|input|write|click|press|tap|select|open|add|remove|delete|submit|login|sign|verify|assert|check|ensure|confirm|expect)\b))",
    re.IGNORECASE,
)


def _tokenize(text: Optional[str]) -> list[str]:
    if not text:
        return []
    return [tok for tok in re.findall(r"[a-z0-9]+", text.lower()) if tok]


@dataclass
class FlowClause:
    """Parsed atomic sub-goal from a plain-English user flow."""

    raw: str
    intent: LiteralIntent
    keywords: list[str] = field(default_factory=list)
    value: Optional[str] = None
    expected_text: Optional[str] = None
    ordinal: Optional[int] = None


LiteralIntent = str  # "search" | "type" | "click" | "assert_visible"


def parse_flow_clauses(flow: str) -> list[FlowClause]:
    """Decompose a plain-English E2E flow string into ordered atomic clauses."""
    cleaned = (flow or "").strip()
    if not cleaned:
        return []

    raw_parts = [part.strip(" .;") for part in _CLAUSE_SPLIT_PATTERN.split(cleaned) if part.strip(" .;")]
    clauses: list[FlowClause] = []

    for part in raw_parts:
        lower = part.lower()
        ordinal: Optional[int] = None
        for word, idx in _ORDINAL_MAP.items():
            if re.search(rf"\b{re.escape(word)}\b", lower):
                ordinal = idx
                break

        # 1. Search intent: e.g. "Search for wireless headphones"
        search_match = re.match(
            r"^(?:search|find|look\s+up)\s+(?:for\s+)?['\"]?(.+?)['\"]?$",
            part,
            flags=re.IGNORECASE,
        )
        if search_match:
            query = search_match.group(1).strip(" '\"")
            clauses.append(
                FlowClause(
                    raw=part,
                    intent="search",
                    keywords=["search", "query", "find"],
                    value=query,
                    ordinal=ordinal,
                )
            )
            continue

        # 2. Assert / Verify intent: e.g. "verify the cart badge updates to 1", "verify Dashboard is visible"
        assert_match = re.match(
            r"^(?:verify|assert|check|ensure|confirm|expect)\s+(?:that\s+)?(.+)$",
            part,
            flags=re.IGNORECASE,
        )
        if assert_match:
            body = assert_match.group(1).strip()
            expected_text: Optional[str] = None

            quoted = re.findall(r"['\"]([^'\"]+)['\"]", body)
            to_val_match = re.search(
                r"\b(?:updates?\s+to|equals?|is\s+equal\s+to|contains?|shows?|displays?|reads?|is)\s+['\"]?([A-Za-z0-9_.+-]+(?:\s+[A-Za-z0-9_.+-]+){0,3})['\"]?$",
                body,
                flags=re.IGNORECASE,
            )

            if quoted:
                expected_text = quoted[-1].strip()
            elif to_val_match:
                candidate_val = to_val_match.group(1).strip()
                if candidate_val.lower() not in {"visible", "shown", "displayed", "present", "true"}:
                    expected_text = candidate_val

            raw_tokens = _tokenize(body)
            exp_tokens = set(_tokenize(expected_text))
            keywords = [
                t
                for t in raw_tokens
                if t not in _STOPWORDS and t not in _ORDINAL_MAP and (t not in exp_tokens or len(raw_tokens) <= 2)
            ]
            if not keywords and expected_text:
                keywords = _tokenize(expected_text)
                if not expected_text:
                    expected_text = body.strip(" '\"")

            if expected_text is None and keywords:
                # e.g. "verify Welcome is visible" -> expected_text="Welcome"
                non_stop = [
                    w
                    for w in re.findall(r"[A-Za-z0-9_.+-]+", body)
                    if w.lower() not in _STOPWORDS
                ]
                if non_stop:
                    expected_text = " ".join(non_stop)

            clauses.append(
                FlowClause(
                    raw=part,
                    intent="assert_visible",
                    keywords=keywords,
                    expected_text=expected_text,
                    ordinal=ordinal,
                )
            )
            continue

        # 3. Type / Fill / Enter intent:
        # Pattern A: "type 'wireless headphones' into search box"
        type_into_match = re.match(
            r"^(?:type|enter|input|write|fill)\s+['\"]?(.+?)['\"]?\s+(?:into|in|to|on)\s+(.+)$",
            part,
            flags=re.IGNORECASE,
        )
        if type_into_match:
            val = type_into_match.group(1).strip(" '\"")
            target_desc = type_into_match.group(2).strip()
            keywords = [t for t in _tokenize(target_desc) if t not in _STOPWORDS and t not in _ORDINAL_MAP]
            if not keywords:
                keywords = _tokenize(target_desc)
            clauses.append(
                FlowClause(
                    raw=part,
                    intent="type",
                    keywords=keywords,
                    value=val,
                    ordinal=ordinal,
                )
            )
            continue

        # Pattern B: "fill search with 'wireless headphones'"
        fill_with_match = re.match(
            r"^fill\s+(.+?)\s+with\s+['\"]?(.+?)['\"]?$",
            part,
            flags=re.IGNORECASE,
        )
        if fill_with_match:
            target_desc = fill_with_match.group(1).strip()
            val = fill_with_match.group(2).strip(" '\"")
            keywords = [t for t in _tokenize(target_desc) if t not in _STOPWORDS and t not in _ORDINAL_MAP]
            clauses.append(
                FlowClause(
                    raw=part,
                    intent="type",
                    keywords=keywords or _tokenize(target_desc),
                    value=val,
                    ordinal=ordinal,
                )
            )
            continue

        # 4. Default interactive action -> Click intent (e.g., "add the first result to cart", "click Login")
        stripped_verb = re.sub(
            r"^(?:click|press|tap|select|choose|open|hit)\s+(?:on\s+)?",
            "",
            part,
            flags=re.IGNORECASE,
        )
        quoted = re.findall(r"['\"]([^'\"]+)['\"]", stripped_verb)
        if quoted:
            keywords = _tokenize(" ".join(quoted))
        else:
            keywords = [
                t
                for t in _tokenize(stripped_verb)
                if t not in _STOPWORDS and t not in _ORDINAL_MAP
            ]
        if not keywords:
            keywords = [t for t in _tokenize(part) if t not in _ORDINAL_MAP]

        clauses.append(
            FlowClause(
                raw=part,
                intent="click",
                keywords=keywords,
                ordinal=ordinal,
            )
        )

    return clauses


class HeuristicSelectorPlanner:
    """Deterministic selector matcher fallback used when GEMINI_API_KEY is unset."""

    CLICKABLE_ROLES = frozenset(
        {
            "button",
            "link",
            "menuitem",
            "tab",
            "checkbox",
            "radio",
            "switch",
            "option",
        }
    )
    EDITABLE_ROLES = frozenset({"textbox", "searchbox", "combobox", "spinbutton"})

    def plan_next(
        self,
        flow: str,
        observation: StepObservation,
        step_history: list[StepRecord],
    ) -> PlannedAction:
        clauses = parse_flow_clauses(flow)
        elements = observation.interactive_elements

        if not clauses:
            return PlannedAction(
                action="done",
                confidence=1.0,
                reasoning="Flow contained no actionable clauses.",
                planner_source="heuristic_fallback",
            )

        passed_steps = [
            step
            for step in step_history
            if step.status in ("passed", "healed") and step.planned_action.action != "done"
        ]

        # Walk clauses in order, mapping completed steps to clauses (accounting for optional search submit click).
        step_cursor = 0
        active_clause_idx = len(clauses)
        needs_search_submit_click = False

        for c_idx, clause in enumerate(clauses):
            if step_cursor >= len(passed_steps):
                active_clause_idx = c_idx
                break

            step = passed_steps[step_cursor]
            if clause.intent == "search" and step.planned_action.action == "type":
                step_cursor += 1
                # Check if a subsequent step already clicked a search button for this clause
                if step_cursor < len(passed_steps) and passed_steps[step_cursor].planned_action.action == "click":
                    clicked_sel = (passed_steps[step_cursor].selector_used or "").lower()
                    clicked_txt = (passed_steps[step_cursor].planned_action.target_text or "").lower()
                    next_clause = clauses[c_idx + 1] if c_idx + 1 < len(clauses) else None
                    # Only consume this click as part of search if it explicitly targeted "search"
                    # and the next clause wasn't itself a "search" click.
                    if ("search" in clicked_sel or "search" in clicked_txt) and (
                        next_clause is None or "search" not in next_clause.keywords
                    ):
                        step_cursor += 1
                        continue

                # If no subsequent steps yet, check whether the next clause target is already visible;
                # if not visible and an explicit Search button exists, click Search before advancing.
                if step_cursor == len(passed_steps) and c_idx + 1 < len(clauses):
                    next_clause = clauses[c_idx + 1]
                    next_match, next_score = self._select_best_element(next_clause, elements)
                    search_btn = self._find_search_submit_button(elements)
                    if search_btn is not None and (next_match is None or next_score < 0.35):
                        active_clause_idx = c_idx
                        needs_search_submit_click = True
                        break
            else:
                step_cursor += 1

        if active_clause_idx >= len(clauses):
            return PlannedAction(
                action="done",
                confidence=0.96,
                reasoning=f"Completed all {len(clauses)} clause(s) in the requested flow.",
                planner_source="heuristic_fallback",
            )

        clause = clauses[active_clause_idx]

        if needs_search_submit_click:
            search_btn = self._find_search_submit_button(elements)
            if search_btn is not None:
                return self._build_action(
                    action="click",
                    element=search_btn,
                    confidence=0.88,
                    reasoning=f"Submitting search query '{clause.value}' via search button '{search_btn.css_selector}'.",
                )

        if clause.intent == "search":
            search_input, score = self._find_search_input(elements)
            if search_input is None:
                return PlannedAction(
                    action="type",
                    css_selector="input[type='search'], input[name*='search'], input",
                    value=clause.value or "",
                    press_enter=True,
                    target_role="searchbox",
                    target_text="search",
                    confidence=0.35,
                    reasoning=f"No explicit search input matched in DOM; attempting generic search selector for '{clause.raw}'.",
                    planner_source="heuristic_fallback",
                )
            return self._build_action(
                action="type",
                element=search_input,
                value=clause.value or "",
                press_enter=True,
                confidence=max(0.65, min(0.98, score)),
                reasoning=(
                    f"Matched clause '{clause.raw}' to search input '{search_input.css_selector}' "
                    f"(role={search_input.role}, placeholder={search_input.placeholder!r})."
                ),
            )

        best_el, best_score = self._select_best_element(clause, elements)
        action_type: ActionType = (
            "type"
            if clause.intent == "type"
            else "assert_visible"
            if clause.intent == "assert_visible"
            else "click"
        )

        if best_el is None:
            fallback_selector = self._fallback_selector_for_clause(clause)
            return PlannedAction(
                action=action_type,
                css_selector=fallback_selector,
                value=clause.value,
                expected_text=clause.expected_text,
                target_role="textbox" if action_type == "type" else "button" if action_type == "click" else "status",
                target_text=" ".join(clause.keywords) or clause.expected_text,
                confidence=0.30,
                reasoning=f"No high-confidence DOM match for clause '{clause.raw}'; trying fallback selector '{fallback_selector}'.",
                planner_source="heuristic_fallback",
            )

        return self._build_action(
            action=action_type,
            element=best_el,
            value=clause.value,
            expected_text=clause.expected_text,
            confidence=max(0.55, min(0.98, round(best_score, 4))),
            reasoning=(
                f"Heuristic matcher selected '{best_el.css_selector}' "
                f"(role={best_el.role}, text={best_el.text!r}, aria-label={best_el.aria_label!r}) "
                f"for clause '{clause.raw}'."
            ),
        )

    def _find_search_input(
        self, elements: list[InteractiveElement]
    ) -> tuple[Optional[InteractiveElement], float]:
        best: Optional[InteractiveElement] = None
        best_score = 0.0
        for el in elements:
            if el.disabled:
                continue
            if el.role not in self.EDITABLE_ROLES and el.tag not in ("input", "textarea"):
                continue
            score = 0.35
            haystack = " ".join(
                filter(
                    None,
                    [
                        el.role,
                        el.input_type,
                        el.placeholder,
                        el.aria_label,
                        el.name,
                        el.css_selector,
                        " ".join(el.attributes.values()),
                    ],
                )
            ).lower()
            if el.role == "searchbox" or el.input_type == "search":
                score += 0.45
            if any(k in haystack for k in ("search", "query", "find", "filter", "keyword")):
                score += 0.35
            score = min(0.98, score)
            if score > best_score:
                best_score = score
                best = el
        return best, best_score

    def _find_search_submit_button(
        self, elements: list[InteractiveElement]
    ) -> Optional[InteractiveElement]:
        for el in elements:
            if el.disabled:
                continue
            if el.role not in ("button", "link") and el.tag != "button":
                continue
            combined = f"{el.text} {el.aria_label or ''} {el.css_selector}".lower()
            if "search" in combined or "find" in combined:
                return el
        return None

    def _select_best_element(
        self,
        clause: FlowClause,
        elements: list[InteractiveElement],
    ) -> tuple[Optional[InteractiveElement], float]:
        scored: list[tuple[float, InteractiveElement]] = []
        for el in elements:
            score = self._score_element_for_clause(clause, el)
            if score > 0.15:
                scored.append((score, el))

        if not scored:
            return None, 0.0

        max_score = max(s for s, _ in scored)

        # When an ordinal ("first", "second", "last") is requested, gather all candidates
        # tied near the top semantic score and sort in visual reading order (top-to-bottom, left-to-right).
        if clause.ordinal is not None:
            near_top = [
                (s, el)
                for s, el in scored
                if s >= max(0.30, max_score - 0.12)
            ]
            near_top.sort(
                key=lambda pair: (
                    round(pair[1].bounding_box.y / 10.0),
                    pair[1].bounding_box.x,
                )
            )
            idx = clause.ordinal
            if idx == -1:
                chosen_score, chosen_el = near_top[-1]
            elif 0 <= idx < len(near_top):
                chosen_score, chosen_el = near_top[idx]
            else:
                chosen_score, chosen_el = near_top[0]
            return chosen_el, chosen_score

        scored.sort(
            key=lambda pair: (
                -round(pair[0], 4),
                round(pair[1].bounding_box.y / 10.0),
                pair[1].bounding_box.x,
            )
        )
        return scored[0][1], scored[0][0]

    def _score_element_for_clause(self, clause: FlowClause, el: InteractiveElement) -> float:
        if clause.intent == "type":
            if el.disabled:
                return 0.0
            if el.role not in self.EDITABLE_ROLES and el.tag not in ("input", "textarea", "select"):
                return 0.0
        elif clause.intent == "click":
            if el.disabled:
                return 0.05

        text_tokens = set(_tokenize(el.text))
        aria_tokens = set(_tokenize(el.aria_label))
        placeholder_tokens = set(_tokenize(el.placeholder))
        name_tokens = set(_tokenize(el.name))
        selector_tokens = set(_tokenize(el.css_selector))
        attr_tokens = set(_tokenize(" ".join(el.attributes.values())))
        all_el_tokens = (
            text_tokens | aria_tokens | placeholder_tokens | name_tokens | selector_tokens | attr_tokens
        )

        kw_list = clause.keywords
        kw_score = 0.0
        if kw_list:
            matched = 0.0
            for kw in kw_list:
                if kw in text_tokens or kw in aria_tokens or kw in placeholder_tokens:
                    matched += 1.0
                elif kw in all_el_tokens:
                    matched += 0.85
                elif any(kw in tok or tok in kw for tok in all_el_tokens if len(tok) >= 3):
                    matched += 0.55
            kw_score = matched / len(kw_list)

        role_bonus = 0.0
        if clause.intent == "click":
            if el.role in self.CLICKABLE_ROLES or el.tag in ("button", "a"):
                role_bonus = 0.25
            else:
                role_bonus = -0.25
        elif clause.intent == "type":
            if el.role in self.EDITABLE_ROLES:
                role_bonus = 0.25
        elif clause.intent == "assert_visible":
            if el.role in ("status", "alert", "heading"):
                role_bonus = 0.12
            if clause.expected_text:
                exp_low = clause.expected_text.lower()
                el_txt_low = (el.text or "").strip().lower()
                el_aria_low = (el.aria_label or "").strip().lower()
                if el_txt_low == exp_low or el_aria_low == exp_low:
                    role_bonus += 0.38
                elif exp_low in el_txt_low or exp_low in el_aria_low:
                    role_bonus += 0.24
                elif kw_score < 0.5:
                    role_bonus -= 0.10

        total = (kw_score * 0.72) + role_bonus
        return max(0.0, min(0.99, total))

    @staticmethod
    def _fallback_selector_for_clause(clause: FlowClause) -> str:
        joined = "-".join(clause.keywords[:3]) if clause.keywords else "target"
        if clause.intent == "type":
            return f"input[name*='{joined}']"
        if clause.intent == "assert_visible":
            return f"[data-testid*='{joined}']"
        return f"button[data-testid*='{joined}']"

    @staticmethod
    def _build_action(
        *,
        action: ActionType,
        element: InteractiveElement,
        confidence: float,
        reasoning: str,
        value: Optional[str] = None,
        press_enter: bool = False,
        expected_text: Optional[str] = None,
    ) -> PlannedAction:
        return PlannedAction(
            action=action,
            css_selector=element.css_selector,
            element_id=element.element_id,
            value=value,
            press_enter=press_enter,
            expected_text=expected_text,
            target_role=element.role,
            target_text=element.text or element.placeholder or None,
            target_aria_label=element.aria_label,
            expected_bbox=element.bounding_box,
            confidence=confidence,
            reasoning=reasoning,
            planner_source="heuristic_fallback",
        )


_GEMINI_SYSTEM_PROMPT = """You are VeriFlow VisionPlanner, an autonomous multimodal browser QA agent.
Given:
1. A plain-English E2E user flow to execute and verify.
2. The history of steps already completed in this run.
3. The current viewport screenshot (PNG).
4. The live interactive DOM + accessibility map (each element has `element_id`, `role`, `aria-label`, `text`, `placeholder`, `value`, `bounding_box`, and `css_selector`).

Output ONLY a single valid JSON object matching this exact schema:
{
  "action": "click" | "type" | "assert_visible" | "done",
  "element_id": <integer element_id from the DOM map, or null if action is "done">,
  "css_selector": "<exact css_selector of the target element, or null if action is 'done'>",
  "value": "<string to type when action is 'type', otherwise null>",
  "press_enter": <boolean, true if pressing Enter after typing submits a search/form>,
  "expected_text": "<substring expected to be visible inside the target element when action is 'assert_visible', otherwise null>",
  "confidence": <float between 0.0 and 1.0>,
  "reasoning": "<concise explanation of why this next action advances or completes the user flow>"
}

Rules:
- Execute one atomic step at a time in logical order of the user flow.
- Never repeat an already-succeeded step unless the UI clearly requires it.
- Prefer `assert_visible` to verify final expectations (e.g., cart badge count, confirmation message) BEFORE returning `done`.
- Return `"action": "done"` ONLY after every part of the user flow (including assertions/verifications) has been satisfied.
"""


class VisionPlanner:
    """Multimodal E2E test planner powered by Gemini (`gemini-2.5-flash`) with deterministic fallback."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.heuristic = HeuristicSelectorPlanner()

    @property
    def active_planner_source(self) -> PlannerSource:
        return (
            "gemini-2.5-flash"
            if self.settings.resolve_gemini_api_key()
            else "heuristic_fallback"
        )

    async def plan_next_action(
        self,
        flow: str,
        observation: StepObservation,
        step_history: list[StepRecord],
    ) -> PlannedAction:
        """Compute the next structured browser action for `flow` given live screenshot and DOM state."""
        api_key = self.settings.resolve_gemini_api_key()
        if not api_key:
            return self.heuristic.plan_next(flow, observation, step_history)

        try:
            planned = await self._plan_with_gemini(
                api_key=api_key,
                flow=flow,
                observation=observation,
                step_history=step_history,
            )
            return self._ground_planned_action(planned, observation.interactive_elements)
        except Exception as exc:
            logger.warning(
                "Gemini planner failed (%s); falling back to deterministic heuristic planner.",
                exc,
            )
            fallback = self.heuristic.plan_next(flow, observation, step_history)
            fallback.reasoning = (
                f"[Fallback after Gemini error: {type(exc).__name__}] {fallback.reasoning}"
            )
            return fallback

    async def _plan_with_gemini(
        self,
        *,
        api_key: str,
        flow: str,
        observation: StepObservation,
        step_history: list[StepRecord],
    ) -> PlannedAction:
        prompt_text = self._build_user_prompt(flow, observation, step_history)
        image_bytes = (
            base64.b64decode(observation.screenshot_base64)
            if observation.screenshot_base64
            else b""
        )

        raw_json_text: Optional[str] = None

        # Primary path: official google-genai SDK
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            contents: list[Any] = []
            if image_bytes:
                contents.append(
                    types.Part.from_bytes(data=image_bytes, mime_type="image/png")
                )
            contents.append(prompt_text)

            response = await client.aio.models.generate_content(
                model=self.settings.gemini_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=_GEMINI_SYSTEM_PROMPT,
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
            raw_json_text = response.text
        except ImportError:
            raw_json_text = await self._call_gemini_rest(
                api_key=api_key,
                prompt_text=prompt_text,
                screenshot_base64=observation.screenshot_base64,
            )

        if not raw_json_text:
            raise ValueError("Gemini returned an empty planning response.")

        parsed = self._parse_json_payload(raw_json_text)
        parsed["planner_source"] = "gemini-2.5-flash"
        return PlannedAction.model_validate(parsed)

    async def _call_gemini_rest(
        self,
        *,
        api_key: str,
        prompt_text: str,
        screenshot_base64: str,
    ) -> str:
        """Direct Gemini v1beta generateContent REST call if google-genai package is unavailable."""
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        parts: list[dict[str, Any]] = []
        if screenshot_base64:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "image/png",
                        "data": screenshot_base64,
                    }
                }
            )
        parts.append({"text": prompt_text})

        payload = {
            "system_instruction": {"parts": [{"text": _GEMINI_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=self.settings.gemini_timeout_seconds) as client:
            resp = await client.post(endpoint, params={"key": api_key}, json=payload)
            resp.raise_for_status()
            body = resp.json()
            candidates = body.get("candidates") or []
            if not candidates:
                raise ValueError("Gemini REST response contained no candidates.")
            content_parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(part.get("text", "") for part in content_parts)

    @staticmethod
    def _build_user_prompt(
        flow: str,
        observation: StepObservation,
        step_history: list[StepRecord],
    ) -> str:
        history_lines: list[str] = []
        for step in step_history:
            act = step.planned_action
            history_lines.append(
                f"- Step {step.step_index}: action={act.action}, selector={step.selector_used!r}, "
                f"value={act.value!r}, expected_text={act.expected_text!r}, status={step.status}"
            )
        history_block = "\n".join(history_lines) if history_lines else "(none yet)"

        dom_payload = [
            el.model_dump(by_alias=True, exclude_none=True)
            for el in observation.interactive_elements[:120]
        ]

        return (
            f"USER FLOW:\n{flow}\n\n"
            f"CURRENT PAGE: url={observation.url} | title={observation.title!r}\n\n"
            f"COMPLETED STEPS:\n{history_block}\n\n"
            f"INTERACTIVE DOM ELEMENTS (JSON):\n{json.dumps(dom_payload, ensure_ascii=False)}\n"
        )

    @staticmethod
    def _parse_json_payload(raw_text: str) -> dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        data = json.loads(cleaned)
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object from Gemini planner.")
        return data

    @staticmethod
    def _ground_planned_action(
        planned: PlannedAction,
        elements: list[InteractiveElement],
    ) -> PlannedAction:
        """Attach rich semantic & bounding-box metadata from the matched DOM element for self-healing."""
        if planned.action == "done":
            return planned

        matched: Optional[InteractiveElement] = None
        if planned.element_id is not None:
            for el in elements:
                if el.element_id == planned.element_id:
                    matched = el
                    break

        if matched is None and planned.css_selector:
            for el in elements:
                if el.css_selector == planned.css_selector:
                    matched = el
                    break

        if matched is not None:
            if not planned.css_selector:
                planned.css_selector = matched.css_selector
            planned.element_id = matched.element_id
            planned.target_role = planned.target_role or matched.role
            planned.target_text = planned.target_text or matched.text or matched.placeholder
            planned.target_aria_label = planned.target_aria_label or matched.aria_label
            planned.expected_bbox = planned.expected_bbox or matched.bounding_box

        return planned
