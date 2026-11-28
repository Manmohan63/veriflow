"""Unit tests for VisionPlanner (Gemini 2.5 Flash multimodal + deterministic heuristic fallback)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.config import Settings
from app.schemas import (
    BoundingBox,
    InteractiveElement,
    PlannedAction,
    StepObservation,
    StepRecord,
)
from app.vision_planner import VisionPlanner, parse_flow_clauses


def _sample_store_elements(cart_count: str = "0") -> list[InteractiveElement]:
    return [
        InteractiveElement(
            element_id=1,
            tag="input",
            role="searchbox",
            aria_label="Search catalog",
            text="",
            placeholder="Search products...",
            input_type="search",
            bounding_box=BoundingBox(x=120, y=24, width=420, height=38),
            css_selector="#catalog-search",
        ),
        InteractiveElement(
            element_id=2,
            tag="span",
            role="status",
            aria_label="Cart badge",
            text=cart_count,
            bounding_box=BoundingBox(x=1120, y=24, width=32, height=28),
            css_selector="[data-testid=\"cart-badge\"]",
        ),
        InteractiveElement(
            element_id=3,
            tag="button",
            role="button",
            aria_label="Add Sony Wireless Headphones to cart",
            text="Add to Cart",
            bounding_box=BoundingBox(x=160, y=260, width=140, height=40),
            css_selector="button[data-testid=\"add-to-cart-1\"]",
        ),
        InteractiveElement(
            element_id=4,
            tag="button",
            role="button",
            aria_label="Add Studio Wireless Headphones to cart",
            text="Add to Cart",
            bounding_box=BoundingBox(x=520, y=260, width=140, height=40),
            css_selector="button[data-testid=\"add-to-cart-2\"]",
        ),
    ]


def test_parse_flow_clauses_decomposes_ecommerce_flow() -> None:
    flow = (
        "Search for wireless headphones, add the first result to cart, "
        "and verify the cart badge updates to 1"
    )
    clauses = parse_flow_clauses(flow)
    assert len(clauses) == 3
    assert clauses[0].intent == "search"
    assert clauses[0].value == "wireless headphones"
    assert clauses[1].intent == "click"
    assert clauses[1].ordinal == 0
    assert "add" in clauses[1].keywords and "cart" in clauses[1].keywords
    assert clauses[2].intent == "assert_visible"
    assert clauses[2].expected_text == "1"


@pytest.mark.asyncio
async def test_heuristic_fallback_plans_complete_flow_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = Settings(gemini_api_key=None)
    planner = VisionPlanner(settings=settings)

    flow = (
        "Search for wireless headphones, add the first result to cart, "
        "and verify the cart badge updates to 1"
    )

    obs_initial = StepObservation(
        url="http://localhost/store",
        title="Mock Store",
        viewport_width=1280,
        viewport_height=800,
        interactive_elements=_sample_store_elements(cart_count="0"),
    )

    # Step 1: Search
    action_1 = await planner.plan_next_action(flow, obs_initial, [])
    assert action_1.planner_source == "heuristic_fallback"
    assert action_1.action == "type"
    assert action_1.css_selector == "#catalog-search"
    assert action_1.value == "wireless headphones"
    assert action_1.confidence >= 0.65

    history = [
        StepRecord(
            step_index=1,
            planned_action=action_1,
            status="passed",
            selector_used=action_1.css_selector,
        )
    ]

    # Step 2: Add the first result to cart
    action_2 = await planner.plan_next_action(flow, obs_initial, history)
    assert action_2.action == "click"
    assert action_2.css_selector == 'button[data-testid="add-to-cart-1"]'

    history.append(
        StepRecord(
            step_index=2,
            planned_action=action_2,
            status="passed",
            selector_used=action_2.css_selector,
        )
    )

    # Step 3: Verify cart badge updates to 1
    obs_after_add = StepObservation(
        url="http://localhost/store",
        title="Mock Store",
        viewport_width=1280,
        viewport_height=800,
        interactive_elements=_sample_store_elements(cart_count="1"),
    )
    action_3 = await planner.plan_next_action(flow, obs_after_add, history)
    assert action_3.action == "assert_visible"
    assert action_3.css_selector == '[data-testid="cart-badge"]'
    assert action_3.expected_text == "1"

    history.append(
        StepRecord(
            step_index=3,
            planned_action=action_3,
            status="passed",
            selector_used=action_3.css_selector,
        )
    )

    # Step 4: Done
    action_4 = await planner.plan_next_action(flow, obs_after_add, history)
    assert action_4.action == "done"


@pytest.mark.asyncio
async def test_gemini_planner_grounds_element_metadata_and_falls_back_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    settings = Settings(gemini_api_key="test-gemini-key")
    planner = VisionPlanner(settings=settings)
    assert planner.active_planner_source == "gemini-2.5-flash"

    obs = StepObservation(
        url="http://localhost/store",
        title="Mock Store",
        viewport_width=1280,
        viewport_height=800,
        interactive_elements=_sample_store_elements(cart_count="0"),
    )

    mocked_gemini = AsyncMock(
        return_value=PlannedAction(
            action="click",
            element_id=3,
            confidence=0.94,
            reasoning="Clicking the first wireless headphones Add to Cart button.",
            planner_source="gemini-2.5-flash",
        )
    )
    monkeypatch.setattr(planner, "_plan_with_gemini", mocked_gemini)

    result = await planner.plan_next_action("Add wireless headphones to cart", obs, [])
    assert result.planner_source == "gemini-2.5-flash"
    assert result.css_selector == 'button[data-testid="add-to-cart-1"]'
    assert result.target_role == "button"
    assert result.expected_bbox is not None

    # Simulate transient Gemini outage -> must gracefully fall back to heuristic planner
    monkeypatch.setattr(
        planner,
        "_plan_with_gemini",
        AsyncMock(side_effect=RuntimeError("Quota exceeded")),
    )
    fallback_result = await planner.plan_next_action(
        "Search for wireless headphones",
        obs,
        [],
    )
    assert fallback_result.planner_source == "heuristic_fallback"
    assert fallback_result.action == "type"
    assert fallback_result.css_selector == "#catalog-search"
