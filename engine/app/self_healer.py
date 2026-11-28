"""Self-healing locator recovery using semantic text, ARIA role, and relative layout similarity."""

from __future__ import annotations

import logging
import math
import re
from difflib import SequenceMatcher
from typing import Optional

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.browser_runner import BrowserRunner
from app.config import Settings, get_settings
from app.schemas import (
    ActionType,
    BoundingBox,
    InteractiveElement,
    PlannedAction,
    SelectorHealedDiff,
)

logger = logging.getLogger(__name__)

_SELECTOR_NOISE_TOKENS = frozenset(
    {
        "div",
        "span",
        "nth",
        "of",
        "type",
        "child",
        "first",
        "last",
        "el",
        "element",
        "node",
        "js",
        "css",
        "ui",
        "app",
        "root",
        "main",
        "container",
        "wrapper",
        "old",
        "legacy",
        "v1",
        "v2",
        "v3",
        "data",
        "testid",
        "test",
        "qa",
        "cy",
        "id",
        "class",
    }
)

_ROLE_EQUIVALENCE_GROUPS: list[frozenset[str]] = [
    frozenset({"button", "link", "menuitem", "tab"}),
    frozenset({"textbox", "searchbox", "combobox", "spinbutton"}),
    frozenset({"checkbox", "switch", "radio", "menuitemcheckbox"}),
    frozenset({"status", "alert", "heading", "region", "generic"}),
]


def _normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip().lower()


def _extract_words(value: Optional[str]) -> list[str]:
    if not value:
        return []
    # Split camelCase before tokenizing alphanumeric segments
    uncamel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    return [tok for tok in re.findall(r"[a-z0-9]+", uncamel.lower()) if tok]


def extract_selector_hints(selector: str) -> tuple[Optional[str], list[str]]:
    """Extract implied ARIA role and semantic keyword hints from a broken CSS/ID selector."""
    raw_tokens = _extract_words(selector)

    inferred_role: Optional[str] = None
    token_set = set(raw_tokens)
    if token_set & {"button", "btn", "cta", "submit"}:
        inferred_role = "button"
    elif token_set & {"search", "searchbox"}:
        inferred_role = "searchbox"
    elif token_set & {"input", "field", "textbox", "textarea", "email", "password"}:
        inferred_role = "textbox"
    elif token_set & {"link", "navlink", "href"}:
        inferred_role = "link"
    elif token_set & {"badge", "count", "counter", "status", "alert", "toast"}:
        inferred_role = "status"

    meaningful = [
        tok
        for tok in raw_tokens
        if tok not in _SELECTOR_NOISE_TOKENS
        and tok not in {"button", "btn", "input", "tag", "html", "body"}
        and not tok.isdigit()
        and len(tok) >= 2
    ]
    # Deduplicate while preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for tok in meaningful:
        if tok not in seen:
            seen.add(tok)
            ordered.append(tok)
    return inferred_role, ordered


def string_similarity(a: Optional[str], b: Optional[str]) -> float:
    """Compute hybrid token-overlap + sequence similarity in [0.0, 1.0]."""
    norm_a = _normalize_text(a)
    norm_b = _normalize_text(b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    words_a = set(_extract_words(norm_a))
    words_b = set(_extract_words(norm_b))
    jaccard = len(words_a & words_b) / len(words_a | words_b) if (words_a and words_b) else 0.0
    containment = 0.88 if (norm_a in norm_b or norm_b in norm_a) else 0.0
    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    return round(max(containment, (0.55 * jaccard) + (0.45 * seq_ratio)), 4)


class SelfHealer:
    """Re-grounds broken CSS/ID selectors using semantic text, ARIA role, and relative layout similarity."""

    EDITABLE_ROLES = frozenset({"textbox", "searchbox", "combobox", "spinbutton"})

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.total_attempts: int = 0
        self.total_healed: int = 0

    def heal_selector(
        self,
        *,
        step_index: int,
        failed_action: PlannedAction,
        candidates: list[InteractiveElement],
        viewport_width: int = 1280,
        viewport_height: int = 800,
    ) -> Optional[SelectorHealedDiff]:
        """Find the best replacement InteractiveElement after `failed_action.css_selector` times out."""
        old_selector = (failed_action.css_selector or "").strip()
        if not candidates:
            return None

        hint_role, selector_tokens = extract_selector_hints(old_selector)
        desired_role = (
            failed_action.target_role
            or hint_role
            or self._default_role_for_action(failed_action.action)
        )
        desired_text = (
            failed_action.target_text
            or failed_action.expected_text
            or (" ".join(selector_tokens) if selector_tokens else None)
        )
        desired_aria = failed_action.target_aria_label

        best_candidate: Optional[InteractiveElement] = None
        best_score: float = 0.0
        best_breakdown: dict[str, float] = {}

        for candidate in candidates:
            if candidate.css_selector == old_selector:
                continue
            if not self._is_action_compatible(failed_action.action, candidate):
                continue

            text_score = self._score_semantic_text(
                desired_text=desired_text,
                expected_text=failed_action.expected_text,
                selector_tokens=selector_tokens,
                candidate=candidate,
            )
            aria_role_score = self._score_role_and_aria(
                desired_role=desired_role,
                desired_aria=desired_aria,
                selector_tokens=selector_tokens,
                candidate=candidate,
            )
            layout_score = self._score_layout_similarity(
                expected_bbox=failed_action.expected_bbox,
                candidate_bbox=candidate.bounding_box,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
            )
            selector_hint_score = self._score_selector_hints(selector_tokens, candidate)

            if failed_action.expected_bbox is not None:
                composite = (
                    0.38 * text_score
                    + 0.28 * aria_role_score
                    + 0.22 * layout_score
                    + 0.12 * selector_hint_score
                )
            else:
                composite = (
                    0.44 * text_score
                    + 0.32 * aria_role_score
                    + 0.08 * layout_score
                    + 0.16 * selector_hint_score
                )

            if candidate.disabled and failed_action.action in ("click", "type"):
                composite *= 0.35

            composite = round(max(0.0, min(1.0, composite)), 4)
            if composite > best_score:
                best_score = composite
                best_candidate = candidate
                best_breakdown = {
                    "semantic_text": round(text_score, 4),
                    "aria_role": round(aria_role_score, 4),
                    "layout_similarity": round(layout_score, 4),
                    "selector_hints": round(selector_hint_score, 4),
                }

        if best_candidate is None or best_score < self.settings.healing_min_confidence:
            return None

        reason = (
            f"Selector '{old_selector}' timed out; re-grounded to '{best_candidate.css_selector}' "
            f"(role='{best_candidate.role}', text={best_candidate.text!r}, "
            f"aria-label={best_candidate.aria_label!r}) with confidence {best_score:.2f}."
        )
        return SelectorHealedDiff(
            event="SELECTOR_HEALED",
            step_index=step_index,
            action=failed_action.action,
            old_selector=old_selector,
            new_selector=best_candidate.css_selector,
            confidence=best_score,
            score_breakdown=best_breakdown,
            matched_element=best_candidate,
            reason=reason,
        )

    async def execute_with_healing(
        self,
        *,
        runner: BrowserRunner,
        step_index: int,
        action: PlannedAction,
        timeout_ms: Optional[int] = None,
    ) -> tuple[Optional[str], Optional[SelectorHealedDiff]]:
        """Execute `action` on `runner`; on selector `TimeoutError`, heal and retry automatically."""
        if action.action == "done":
            return None, None

        try:
            await runner.execute_action(action, timeout_ms=timeout_ms)
            return action.css_selector, None
        except (PlaywrightTimeoutError, TimeoutError) as first_timeout:
            self.total_attempts += 1
            old_selector = action.css_selector or "<empty>"
            logger.info(
                "Step %d selector '%s' timed out (%s); invoking SelfHealer...",
                step_index,
                old_selector,
                first_timeout,
            )

            live_elements, _ = await runner.extract_dom_and_accessibility()
            healed_diff = self.heal_selector(
                step_index=step_index,
                failed_action=action,
                candidates=live_elements,
                viewport_width=runner.viewport_width,
                viewport_height=runner.viewport_height,
            )
            if healed_diff is None:
                logger.error(
                    "SelfHealer could not find a replacement above threshold %.2f for '%s'.",
                    self.settings.healing_min_confidence,
                    old_selector,
                )
                raise

            healed_action = action.model_copy(
                update={
                    "css_selector": healed_diff.new_selector,
                    "element_id": healed_diff.matched_element.element_id,
                }
            )
            await runner.execute_action(healed_action, timeout_ms=timeout_ms)
            self.total_healed += 1
            logger.info(
                "SELECTOR_HEALED at step %d: '%s' -> '%s' (confidence=%.2f)",
                step_index,
                healed_diff.old_selector,
                healed_diff.new_selector,
                healed_diff.confidence,
            )
            return healed_diff.new_selector, healed_diff

    @classmethod
    def _is_action_compatible(cls, action: ActionType, candidate: InteractiveElement) -> bool:
        if action == "type":
            return candidate.role in cls.EDITABLE_ROLES or candidate.tag in (
                "input",
                "textarea",
                "select",
            )
        return True

    @staticmethod
    def _default_role_for_action(action: ActionType) -> str:
        if action == "type":
            return "textbox"
        if action == "click":
            return "button"
        return "status"

    @staticmethod
    def _score_semantic_text(
        *,
        desired_text: Optional[str],
        expected_text: Optional[str],
        selector_tokens: list[str],
        candidate: InteractiveElement,
    ) -> float:
        cand_surfaces = [
            candidate.text,
            candidate.placeholder,
            candidate.aria_label,
            candidate.value,
            candidate.name,
        ]
        scores: list[float] = []
        if desired_text:
            scores.extend(string_similarity(desired_text, surf) for surf in cand_surfaces if surf)
        if expected_text:
            scores.extend(string_similarity(expected_text, surf) for surf in cand_surfaces if surf)

        if selector_tokens:
            cand_words = set(
                _extract_words(
                    " ".join(
                        filter(
                            None,
                            [
                                candidate.text,
                                candidate.placeholder,
                                candidate.aria_label,
                                candidate.name,
                            ],
                        )
                    )
                )
            )
            if cand_words:
                hits = sum(
                    1.0
                    if tok in cand_words
                    else 0.6
                    if any(tok in cw or cw in tok for cw in cand_words if len(cw) >= 3)
                    else 0.0
                    for tok in selector_tokens
                )
                scores.append(min(1.0, hits / len(selector_tokens)))

        return max(scores) if scores else 0.0

    @staticmethod
    def _score_role_and_aria(
        *,
        desired_role: Optional[str],
        desired_aria: Optional[str],
        selector_tokens: list[str],
        candidate: InteractiveElement,
    ) -> float:
        role_sim = 0.4
        if desired_role:
            d_role = desired_role.lower()
            c_role = candidate.role.lower()
            if d_role == c_role:
                role_sim = 1.0
            elif any(d_role in grp and c_role in grp for grp in _ROLE_EQUIVALENCE_GROUPS):
                role_sim = 0.72
            else:
                role_sim = 0.15

        if desired_aria:
            aria_sim = max(
                string_similarity(desired_aria, candidate.aria_label),
                string_similarity(desired_aria, candidate.text),
                string_similarity(desired_aria, candidate.placeholder),
            )
            return round((0.55 * role_sim) + (0.45 * aria_sim), 4)

        if candidate.aria_label and selector_tokens:
            aria_sim = string_similarity(" ".join(selector_tokens), candidate.aria_label)
            return round((0.65 * role_sim) + (0.35 * aria_sim), 4)

        return round(role_sim, 4)

    @staticmethod
    def _score_layout_similarity(
        *,
        expected_bbox: Optional[BoundingBox],
        candidate_bbox: BoundingBox,
        viewport_width: int,
        viewport_height: int,
    ) -> float:
        vw = max(1.0, float(viewport_width))
        vh = max(1.0, float(viewport_height))

        if expected_bbox is None:
            # Prefer elements cleanly inside the primary visible viewport.
            in_viewport = (
                0.0 <= candidate_bbox.center_x <= vw and 0.0 <= candidate_bbox.center_y <= vh
            )
            return 0.70 if in_viewport else 0.35

        dx = (candidate_bbox.center_x - expected_bbox.center_x) / vw
        dy = (candidate_bbox.center_y - expected_bbox.center_y) / vh
        norm_dist = math.hypot(dx, dy)
        pos_sim = max(0.0, 1.0 - (norm_dist * 1.5))

        w_ratio = min(candidate_bbox.width, expected_bbox.width) / max(
            candidate_bbox.width, expected_bbox.width, 1.0
        )
        h_ratio = min(candidate_bbox.height, expected_bbox.height) / max(
            candidate_bbox.height, expected_bbox.height, 1.0
        )
        size_sim = math.sqrt(max(0.0, w_ratio * h_ratio))
        return round((0.75 * pos_sim) + (0.25 * size_sim), 4)

    @staticmethod
    def _score_selector_hints(
        selector_tokens: list[str],
        candidate: InteractiveElement,
    ) -> float:
        if not selector_tokens:
            return 0.5

        bag = set(
            _extract_words(
                " ".join(
                    filter(
                        None,
                        [
                            candidate.css_selector,
                            candidate.text,
                            candidate.aria_label,
                            candidate.placeholder,
                            candidate.name,
                            " ".join(candidate.attributes.values()),
                        ],
                    )
                )
            )
        )
        if not bag:
            return 0.0

        matched = 0.0
        for tok in selector_tokens:
            if tok in bag:
                matched += 1.0
            elif any(tok in b or b in tok for b in bag if len(b) >= 3):
                matched += 0.65
        return round(min(1.0, matched / len(selector_tokens)), 4)
