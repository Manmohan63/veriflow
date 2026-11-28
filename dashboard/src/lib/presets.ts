import type { SavedStepSpec } from "@/types/veriflow";

export interface FlowPreset {
  id: string;
  title: string;
  badge: string;
  flow: string;
  baselineSteps: SavedStepSpec[];
  forceBaselineReplay?: boolean;
}

export const PRESET_FLOWS: FlowPreset[] = [
  {
    id: "search-add-badge",
    title: "Search & Cart Badge",
    badge: "3 Steps",
    flow: "Search for wireless headphones, add the first result to cart, and verify the cart badge updates to 1",
    baselineSteps: [
      {
        action: "type",
        css_selector: "#search-catalog-input",
        value: "wireless headphones",
        press_enter: true,
        target_role: "searchbox",
        target_text: "Search products",
        target_aria_label: "Search store catalog",
      },
      {
        action: "click",
        css_selector: "#btn-add-cart-headphones-1",
        target_role: "button",
        target_text: "Add to Cart",
        target_aria_label: "Add AeroPulse ANC Wireless Headphones to cart",
      },
      {
        action: "assert_visible",
        css_selector: "#cart-badge-count",
        expected_text: "1",
        target_role: "status",
        target_aria_label: "Cart badge",
      },
    ],
  },
  {
    id: "full-instant-checkout",
    title: "Instant Checkout E2E",
    badge: "4 Steps",
    flow: "Search for wireless headphones, add the first result to cart, click Checkout, and verify Order Confirmed is visible",
    baselineSteps: [
      {
        action: "type",
        css_selector: "#search-catalog-input",
        value: "wireless headphones",
        press_enter: true,
        target_role: "searchbox",
        target_text: "Search products",
        target_aria_label: "Search store catalog",
      },
      {
        action: "click",
        css_selector: "#btn-add-cart-headphones-1",
        target_role: "button",
        target_text: "Add to Cart",
        target_aria_label: "Add AeroPulse ANC Wireless Headphones to cart",
      },
      {
        action: "click",
        css_selector: "#btn-checkout-trigger",
        target_role: "button",
        target_text: "Checkout",
        target_aria_label: "Proceed to checkout",
      },
      {
        action: "assert_visible",
        css_selector: "#order-confirmed-banner",
        expected_text: "Order Confirmed",
        target_role: "status",
        target_aria_label: "Order confirmation status",
      },
    ],
  },
  {
    id: "chaos-self-healing-suite",
    title: "Self-Healing Chaos Suite",
    badge: "Auto-Heal",
    flow: "Search for wireless headphones, add the first result to cart, click Checkout, and verify Order Confirmed is visible",
    forceBaselineReplay: true,
    baselineSteps: [
      {
        action: "type",
        css_selector: "#search-catalog-input",
        value: "wireless headphones",
        press_enter: true,
        target_role: "searchbox",
        target_text: "Search products",
        target_aria_label: "Search store catalog",
        description: "Type query into baseline #search-catalog-input",
      },
      {
        action: "click",
        css_selector: "#btn-add-cart-headphones-1",
        target_role: "button",
        target_text: "Add to Cart",
        target_aria_label: "Add AeroPulse ANC Wireless Headphones to cart",
        description: "Click baseline #btn-add-cart-headphones-1 CTA",
      },
      {
        action: "click",
        css_selector: "#btn-checkout-trigger",
        target_role: "button",
        target_text: "Checkout",
        target_aria_label: "Proceed to checkout",
        description: "Click baseline #btn-checkout-trigger CTA",
      },
      {
        action: "assert_visible",
        css_selector: "#order-confirmed-banner",
        expected_text: "Order Confirmed",
        target_role: "status",
        target_aria_label: "Order confirmation status",
        description: "Verify baseline #order-confirmed-banner confirmation",
      },
    ],
  },
];
