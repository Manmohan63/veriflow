"""Unit tests for SelfHealer semantic text + ARIA role + layout similarity recovery."""

from __future__ import annotations

from app.schemas import BoundingBox, InteractiveElement, PlannedAction
from app.self_healer import SelfHealer


def test_self_healer_regrounds_broken_button_selector() -> None:
    healer = SelfHealer()

    failed_action = PlannedAction(
        action="click",
        css_selector="#legacy-add-to-cart-btn",
        target_role="button",
        target_text="Add to Cart",
        target_aria_label="Add item to shopping cart",
        expected_bbox=BoundingBox(x=200, y=310, width=140, height=42),
        confidence=1.0,
        reasoning="Saved selector from baseline recording.",
        planner_source="recorded_step",
    )

    candidates = [
        InteractiveElement(
            element_id=1,
            tag="a",
            role="link",
            aria_label="Home",
            text="Home",
            bounding_box=BoundingBox(x=24, y=20, width=60, height=24),
            css_selector='a[href="/"]',
        ),
        InteractiveElement(
            element_id=2,
            tag="button",
            role="button",
            aria_label="Add product to shopping cart",
            text="Add to Bag",
            bounding_box=BoundingBox(x=208, y=315, width=144, height=40),
            css_selector='button[data-testid="purchase-cta"]',
        ),
        InteractiveElement(
            element_id=3,
            tag="button",
            role="button",
            aria_label="Remove item",
            text="Remove",
            bounding_box=BoundingBox(x=900, y=680, width=100, height=36),
            css_selector='button[data-testid="remove-btn"]',
        ),
    ]

    diff = healer.heal_selector(
        step_index=2,
        failed_action=failed_action,
        candidates=candidates,
        viewport_width=1280,
        viewport_height=800,
    )

    assert diff is not None
    assert diff.event == "SELECTOR_HEALED"
    assert diff.old_selector == "#legacy-add-to-cart-btn"
    assert diff.new_selector == 'button[data-testid="purchase-cta"]'
    assert diff.confidence >= 0.65
    assert "semantic_text" in diff.score_breakdown
    assert "aria_role" in diff.score_breakdown
    assert "layout_similarity" in diff.score_breakdown


def test_self_healer_recovers_using_selector_hints_alone_and_enforces_type_affordance() -> None:
    healer = SelfHealer()

    # Only a raw CSS ID selector was saved (no target_text / expected_bbox saved)
    failed_type_action = PlannedAction(
        action="type",
        css_selector="#search-query-input-old",
        value="wireless headphones",
        confidence=1.0,
        planner_source="recorded_step",
    )

    candidates = [
        # A button labeled "Search" must NOT be selected for a `type` action
        InteractiveElement(
            element_id=1,
            tag="button",
            role="button",
            aria_label="Search",
            text="Search",
            bounding_box=BoundingBox(x=540, y=30, width=90, height=38),
            css_selector='button[data-testid="search-submit"]',
        ),
        # Refactored search input
        InteractiveElement(
            element_id=2,
            tag="input",
            role="searchbox",
            aria_label="Search store catalog",
            placeholder="Search products...",
            input_type="search",
            bounding_box=BoundingBox(x=120, y=30, width=410, height=38),
            css_selector='input[data-testid="global-search-field"]',
        ),
    ]

    diff = healer.heal_selector(
        step_index=1,
        failed_action=failed_type_action,
        candidates=candidates,
    )

    assert diff is not None
    assert diff.new_selector == 'input[data-testid="global-search-field"]'
