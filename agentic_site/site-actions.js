// Registers VeriFlow's page operations as Open Agentic Web website_* tools.
import { App } from "./js/app.js";

class SiteActions {
  static registerActions(actions) {
    actions.register(SiteActions.getVeriflowStateAction());
    actions.register(SiteActions.addCartItemAction());
    actions.register(SiteActions.setCartQuantityAction());
    actions.register(SiteActions.setSelectorChaosAction());
    actions.register(SiteActions.runSelfHealingAuditAction());
    actions.register(SiteActions.commitRegressionSuiteAction());
  }

  static getVeriflowStateAction() {
    return {
      name: "get_veriflow_state",
      description:
        "Read the live Chaos Shop product catalog, active DOM CSS/ARIA selectors, selectorChaosEnabled status, current sandbox cart items and subtotal, current state version, latest self-healing audit, committed Playwright regression suites, and unsupported capabilities. Call this before answering questions about products, DOM selectors, cart totals, or audits, and in the same turn before calling website_commit_regression_suite.",
      effect: "read",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: SiteActions.getVeriflowState,
    };
  }

  static getVeriflowState() {
    return App.page.getState();
  }

  static addCartItemAction() {
    return {
      name: "add_cart_item",
      description:
        "Call only when the visitor asks to add a Chaos Shop item to the sandbox cart, using a valid product id from website_get_veriflow_state. Reversible on the page. Returns the updated page state and new version, or ok false with a reason.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["id", "quantity"],
        properties: {
          id: {
            type: "string",
            enum: App.page.catalogIds(),
            description: "Product ID from website_get_veriflow_state.",
          },
          quantity: {
            type: "integer",
            minimum: 1,
            maximum: 20,
            description: "Units to add (1 to 20).",
          },
        },
      },
      execute: SiteActions.addCartItem,
    };
  }

  static addCartItem(args) {
    return App.page.addCartItem(args.id, args.quantity);
  }

  static setCartQuantityAction() {
    return {
      name: "set_cart_quantity",
      description:
        "Adjust the sandbox cart quantity for a product ID (1 to 20, or 0 to clear it from the cart; items can always be re-added). Returns updated page state and new version, or ok false with a reason.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["id", "quantity"],
        properties: {
          id: {
            type: "string",
            enum: App.page.catalogIds(),
            description: "Product ID in the Chaos Shop catalog.",
          },
          quantity: {
            type: "integer",
            minimum: 0,
            maximum: 20,
            description: "New quantity in the sandbox cart (0 clears the item).",
          },
        },
      },
      execute: SiteActions.setCartQuantity,
    };
  }

  static setCartQuantity(args) {
    return App.page.setCartQuantity(args.id, args.quantity);
  }

  static setSelectorChaosAction() {
    return {
      name: "set_selector_chaos",
      description:
        "Enable or disable live DOM Selector Chaos Mode on the page (mutating canonical CSS IDs into randomized data-chaos-uid attributes to test ARIA self-healing). Reversible at any time. Returns the live selector snapshot and new version.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["enabled"],
        properties: {
          enabled: {
            type: "boolean",
            description: "True to mutate CSS IDs (Chaos Mode), false to restore canonical CSS IDs.",
          },
        },
      },
      execute: SiteActions.setSelectorChaos,
    };
  }

  static setSelectorChaos(args) {
    return App.page.setSelectorChaos(args.enabled);
  }

  static runSelfHealingAuditAction() {
    return {
      name: "run_self_healing_audit",
      description:
        "Run VeriFlow's self-healing DOM & ARIA locator audit for a plain-English user flow goal on the live page, generating healed Playwright locators and TypeScript spec code. Reversible preview that updates the audit panel and returns the audit report plus new version.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["flowGoal"],
        properties: {
          flowGoal: {
            type: "string",
            minLength: 3,
            maxLength: 240,
            description: "Plain-English E2E test flow goal to audit and synthesize.",
          },
        },
      },
      execute: SiteActions.runSelfHealingAudit,
    };
  }

  static runSelfHealingAudit(args) {
    return App.page.runSelfHealingAudit(args.flowGoal);
  }

  static commitRegressionSuiteAction() {
    return {
      name: "commit_regression_suite",
      description:
        "Commit an immutable verified Playwright regression suite receipt for the current audit and sandbox cart. First ask the visitor for suiteName and reviewerName if they have not provided both. In the same turn you call this tool, call website_get_veriflow_state first (or use the version returned by an audit/cart change in this turn) so expectedVersion matches. The browser opens a confirmation dialog for the visitor before recording the receipt.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["suiteName", "reviewerName", "expectedVersion"],
        properties: {
          suiteName: {
            type: "string",
            minLength: 3,
            maxLength: 80,
            description: "Name of the regression suite given by the visitor.",
          },
          reviewerName: {
            type: "string",
            minLength: 2,
            maxLength: 80,
            description: "Reviewer or engineer name given by the visitor.",
          },
          expectedVersion: {
            type: "integer",
            minimum: 1,
            description: "Latest state version read in this turn from website_get_veriflow_state or a write tool receipt.",
          },
        },
      },
      execute: SiteActions.commitRegressionSuite,
    };
  }

  static commitRegressionSuite(args) {
    return App.page.commitRegressionSuite(args);
  }
}

export const registerActions = SiteActions.registerActions;
