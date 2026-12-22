// Pure data and deterministic self-healing locator logic for VeriFlow's Open Agentic Website.
// Safe to import in both the main browser page and the headless cross-origin action bridge.

export class VeriFlowData {
  static CATALOG = [
    {
      id: "VF-HP-01",
      name: "SonicPulse ANC Wireless Headphones",
      category: "Audio",
      priceUsd: 199,
      inStock: true,
      canonicalSelector: "#btn-add-VF-HP-01",
      chaosSelector: "[data-chaos-uid='mut_9f2a_hp01']",
      ariaRole: "button",
      ariaLabel: "Add SonicPulse ANC Wireless Headphones to cart",
    },
    {
      id: "VF-KB-02",
      name: "TactilePro 75% Hot-Swap Mechanical Keyboard",
      category: "Peripherals",
      priceUsd: 149,
      inStock: true,
      canonicalSelector: "#btn-add-VF-KB-02",
      chaosSelector: "[data-chaos-uid='mut_4c81_kb02']",
      ariaRole: "button",
      ariaLabel: "Add TactilePro 75% Hot-Swap Mechanical Keyboard to cart",
    },
    {
      id: "VF-MN-03",
      name: "UltraSharp 27-inch 4K USB-C Studio Monitor",
      category: "Displays",
      priceUsd: 389,
      inStock: true,
      canonicalSelector: "#btn-add-VF-MN-03",
      chaosSelector: "[data-chaos-uid='mut_7d19_mn03']",
      ariaRole: "button",
      ariaLabel: "Add UltraSharp 27-inch 4K USB-C Studio Monitor to cart",
    },
    {
      id: "VF-DK-04",
      name: "ThunderDock 12-in-1 Thunderbolt 4 Hub",
      category: "Accessories",
      priceUsd: 129,
      inStock: true,
      canonicalSelector: "#btn-add-VF-DK-04",
      chaosSelector: "[data-chaos-uid='mut_2e55_dk04']",
      ariaRole: "button",
      ariaLabel: "Add ThunderDock 12-in-1 Thunderbolt 4 Hub to cart",
    },
  ];

  static CORE_CONTROLS = [
    {
      controlId: "catalog-filter",
      purpose: "Filter catalog items by keyword",
      canonicalSelector: "#catalog-search-input",
      chaosSelector: "[data-chaos-uid='mut_input_filter_x9']",
      ariaRole: "searchbox",
      ariaLabel: "Search Chaos Shop products",
    },
    {
      controlId: "commit-suite",
      purpose: "Commit verified Playwright regression suite",
      canonicalSelector: "#commit-suite-btn",
      chaosSelector: "[data-chaos-uid='mut_submit_suite_z3']",
      ariaRole: "button",
      ariaLabel: "Commit Verified Regression Suite",
    },
  ];

  static UNSUPPORTED_CAPABILITIES = [
    "Real credit-card charging or physical shipping fulfillment",
    "Arbitrary third-party URL scraping outside this Chaos Shop sandbox",
    "Server-side Chromium cloud execution (full FastAPI + Playwright Async Chromium runs via the VeriFlow open-source repo)",
    "Promo coupon codes, tax calculations, or user account password resets",
  ];

  static catalogIds() {
    return VeriFlowData.CATALOG.map((item) => item.id);
  }

  static findProduct(id) {
    return VeriFlowData.CATALOG.find((item) => item.id === id) || null;
  }

  static buildSelectorSnapshot(chaosEnabled) {
    const productControls = VeriFlowData.CATALOG.map((item) => ({
      target: item.id,
      expectedCss: item.canonicalSelector,
      liveDomCss: chaosEnabled ? item.chaosSelector : item.canonicalSelector,
      ariaRole: item.ariaRole,
      ariaLabel: item.ariaLabel,
      status: chaosEnabled ? "BROKEN_CSS_ID" : "HEALTHY",
    }));
    const globalControls = VeriFlowData.CORE_CONTROLS.map((ctrl) => ({
      target: ctrl.controlId,
      expectedCss: ctrl.canonicalSelector,
      liveDomCss: chaosEnabled ? ctrl.chaosSelector : ctrl.canonicalSelector,
      ariaRole: ctrl.ariaRole,
      ariaLabel: ctrl.ariaLabel,
      status: chaosEnabled ? "BROKEN_CSS_ID" : "HEALTHY",
    }));
    return [...globalControls, ...productControls];
  }

  static computeSelfHealingAudit(flowGoal, chaosEnabled, cart) {
    const goal = String(flowGoal || "Verify catalog search, cart addition, and checkout button locators").trim();
    const snapshot = VeriFlowData.buildSelectorSnapshot(chaosEnabled);
    const healedRecords = snapshot.map((entry) => {
      if (!chaosEnabled) {
        return {
          target: entry.target,
          originalSelector: entry.expectedCss,
          resolvedLocator: `page.locator('${entry.expectedCss}')`,
          healed: false,
          confidence: 1.0,
          strategy: "canonical-css-id",
        };
      }
      return {
        target: entry.target,
        originalSelector: entry.expectedCss,
        brokenLiveSelector: entry.liveDomCss,
        resolvedLocator: `page.getByRole('${entry.ariaRole}', { name: '${entry.ariaLabel}' })`,
        healed: true,
        confidence: 0.96,
        strategy: "0.60*aria_label + 0.25*role_equivalence + 0.15*bbox_iou",
      };
    });

    const healedCount = healedRecords.filter((r) => r.healed).length;
    const cartLines = cart.length
      ? cart
          .map((c) => {
            const prod = VeriFlowData.findProduct(c.id);
            return prod
              ? `  await page.getByRole('button', { name: '${prod.ariaLabel}' }).click(); // qty ${c.quantity}`
              : "";
          })
          .filter(Boolean)
          .join("\n")
      : `  await page.getByRole('button', { name: '${VeriFlowData.CATALOG[0].ariaLabel}' }).click();`;

    const playwrightSpec = [
      `import { test, expect } from '@playwright/test';`,
      ``,
      `// Flow Goal: ${goal}`,
      `test('VeriFlow self-healed Chaos Shop regression flow', async ({ page }) => {`,
      `  await page.goto(process.env.VERIFLOW_TARGET_URL || 'https://manmohan63.github.io/veriflow/');`,
      `  await expect(page.getByRole('searchbox', { name: 'Search Chaos Shop products' })).toBeVisible();`,
      cartLines,
      `  await expect(page.locator('#cart-summary-box')).toContainText('$');`,
      `});`,
    ].join("\n");

    return {
      auditId: `AUDIT-${chaosEnabled ? "HEALED" : "CLEAN"}-${snapshot.length}`,
      flowGoal: goal,
      selectorChaosActive: chaosEnabled,
      totalLocatorsChecked: snapshot.length,
      brokenCssDetected: healedCount,
      selfHealedCount: healedCount,
      recoveryRatePercent: 100,
      locators: healedRecords,
      generatedPlaywrightSpec: playwrightSpec,
    };
  }
}
