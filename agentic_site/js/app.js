// Interactive page controller for VeriFlow's Open Agentic Website.
// Exports App.page so manual UI buttons and website_* agent tools share one source of truth.

import { VeriFlowData } from "./veriflow-data.js";

export class VeriFlowPage {
  constructor() {
    this.version = 1;
    this.selectorChaosEnabled = false;
    this.filterQuery = "";
    this.cart = [];
    this.latestAudit = null;
    this.committedSuites = [];
    this.nextSuiteSeq = 1001;
  }

  catalogIds() {
    return VeriFlowData.catalogIds();
  }

  cartSubtotalUsd() {
    return this.cart.reduce((sum, entry) => {
      const prod = VeriFlowData.findProduct(entry.id);
      return sum + (prod ? prod.priceUsd * entry.quantity : 0);
    }, 0);
  }

  getState() {
    const cartDetailed = this.cart.map((entry) => {
      const prod = VeriFlowData.findProduct(entry.id);
      return {
        id: entry.id,
        name: prod ? prod.name : entry.id,
        unitPriceUsd: prod ? prod.priceUsd : 0,
        quantity: entry.quantity,
        lineTotalUsd: prod ? prod.priceUsd * entry.quantity : 0,
      };
    });
    return {
      siteName: "VeriFlow Agentic QA & Chaos Shop Workbench",
      repositoryUrl: "https://github.com/Manmohan63/veriflow",
      version: this.version,
      selectorChaosEnabled: this.selectorChaosEnabled,
      filterQuery: this.filterQuery,
      catalog: VeriFlowData.CATALOG.map((item) => ({
        id: item.id,
        name: item.name,
        category: item.category,
        priceUsd: item.priceUsd,
        inStock: item.inStock,
        activeDomSelector: this.selectorChaosEnabled ? item.chaosSelector : item.canonicalSelector,
        ariaRole: item.ariaRole,
        ariaLabel: item.ariaLabel,
      })),
      domSelectors: VeriFlowData.buildSelectorSnapshot(this.selectorChaosEnabled),
      cart: cartDetailed,
      cartItemCount: this.cart.reduce((acc, item) => acc + item.quantity, 0),
      cartSubtotalUsd: this.cartSubtotalUsd(),
      latestAudit: this.latestAudit,
      committedSuites: this.committedSuites.map((s) => ({ ...s })),
      unsupportedCapabilities: [...VeriFlowData.UNSUPPORTED_CAPABILITIES],
    };
  }

  addCartItem(id, quantity = 1) {
    const cleanId = String(id || "").trim();
    const prod = VeriFlowData.findProduct(cleanId);
    if (!prod) {
      return {
        ok: false,
        field: "id",
        reason: `Unknown product id "${cleanId}". Valid product IDs are: ${VeriFlowData.catalogIds().join(", ")}.`,
      };
    }
    const qty = Number(quantity);
    if (!Number.isInteger(qty) || qty < 1 || qty > 20) {
      return {
        ok: false,
        field: "quantity",
        reason: "Quantity must be a whole number between 1 and 20.",
      };
    }
    const existing = this.cart.find((item) => item.id === cleanId);
    if (existing) {
      if (existing.quantity + qty > 20) {
        return {
          ok: false,
          field: "quantity",
          reason: `Cannot exceed 20 units of ${prod.name} in the sandbox cart (currently ${existing.quantity}).`,
        };
      }
      existing.quantity += qty;
    } else {
      this.cart.push({ id: cleanId, quantity: qty });
    }
    this.version += 1;
    this.render();
    return {
      ok: true,
      addedId: cleanId,
      addedQuantity: qty,
      state: this.getState(),
    };
  }

  setCartQuantity(id, quantity) {
    const cleanId = String(id || "").trim();
    const prod = VeriFlowData.findProduct(cleanId);
    if (!prod) {
      return {
        ok: false,
        field: "id",
        reason: `Unknown product id "${cleanId}". Valid product IDs are: ${VeriFlowData.catalogIds().join(", ")}.`,
      };
    }
    const qty = Number(quantity);
    if (!Number.isInteger(qty) || qty < 0 || qty > 20) {
      return {
        ok: false,
        field: "quantity",
        reason: "Quantity must be a whole number between 0 and 20 (use 0 to clear the item from the sandbox cart).",
      };
    }
    const idx = this.cart.findIndex((item) => item.id === cleanId);
    if (qty === 0) {
      if (idx === -1) {
        return {
          ok: false,
          field: "id",
          reason: `Product "${cleanId}" is not currently in the sandbox cart.`,
        };
      }
      this.cart.splice(idx, 1);
    } else if (idx >= 0) {
      this.cart[idx].quantity = qty;
    } else {
      this.cart.push({ id: cleanId, quantity: qty });
    }
    this.version += 1;
    this.render();
    return {
      ok: true,
      updatedId: cleanId,
      updatedQuantity: qty,
      state: this.getState(),
    };
  }

  setSelectorChaos(enabled) {
    if (typeof enabled !== "boolean") {
      return {
        ok: false,
        field: "enabled",
        reason: "The enabled flag must be true or false.",
      };
    }
    this.selectorChaosEnabled = enabled;
    this.version += 1;
    this.render();
    return {
      ok: true,
      selectorChaosEnabled: this.selectorChaosEnabled,
      domSelectors: VeriFlowData.buildSelectorSnapshot(this.selectorChaosEnabled),
      version: this.version,
    };
  }

  runSelfHealingAudit(flowGoal) {
    const cleanGoal = String(flowGoal || "").trim();
    if (!cleanGoal) {
      return {
        ok: false,
        field: "flowGoal",
        reason: "Provide a non-empty plain-English flowGoal to audit.",
      };
    }
    if (cleanGoal.length > 240) {
      return {
        ok: false,
        field: "flowGoal",
        reason: "flowGoal must be 240 characters or fewer.",
      };
    }
    this.latestAudit = VeriFlowData.computeSelfHealingAudit(
      cleanGoal,
      this.selectorChaosEnabled,
      this.cart
    );
    this.version += 1;
    this.render();
    return {
      ok: true,
      audit: this.latestAudit,
      version: this.version,
    };
  }

  checkRegressionCommit(args = {}) {
    const suiteName = String(args.suiteName || "").trim();
    const reviewerName = String(args.reviewerName || "").trim();
    const expectedVersion = args.expectedVersion;

    if (!suiteName || suiteName.length < 3 || suiteName.length > 80) {
      return {
        ok: false,
        field: "suiteName",
        reason: "Suite name must be between 3 and 80 characters.",
      };
    }
    if (!reviewerName || reviewerName.length < 2 || reviewerName.length > 80) {
      return {
        ok: false,
        field: "reviewerName",
        reason: "Reviewer name must be between 2 and 80 characters.",
      };
    }
    if (!Number.isInteger(expectedVersion) || expectedVersion !== this.version) {
      return {
        ok: false,
        field: "expectedVersion",
        reason: `Page state changed (expectedVersion ${expectedVersion} does not match current version ${this.version}). Read website_get_veriflow_state first and retry.`,
      };
    }
    if (!this.latestAudit && this.cart.length === 0) {
      return {
        ok: false,
        field: "suiteName",
        reason: "Run a self-healing locator audit or add at least one Chaos Shop item to the cart before committing a regression suite.",
      };
    }

    const auditUsed =
      this.latestAudit ||
      VeriFlowData.computeSelfHealingAudit(
        `Verify Chaos Shop checkout flow for ${suiteName}`,
        this.selectorChaosEnabled,
        this.cart
      );

    const cartItemsSummary = this.cart.length
      ? this.cart
          .map((item) => {
            const p = VeriFlowData.findProduct(item.id);
            return `${item.quantity}x ${p ? p.name : item.id}`;
          })
          .join(", ")
      : "Default smoke flow (no cart items locked)";

    return {
      ok: true,
      suiteName,
      reviewerName,
      selectorChaosActive: this.selectorChaosEnabled,
      healedLocatorsCount: auditUsed.selfHealedCount,
      totalLocatorsCount: auditUsed.totalLocatorsChecked,
      cartItemsSummary,
      cartSubtotalUsd: this.cartSubtotalUsd(),
      auditUsed,
    };
  }

  commitRegressionSuite(args = {}) {
    const check = this.checkRegressionCommit(args);
    if (!check.ok) {
      return check;
    }
    const receipt = {
      suiteId: `VF-SUITE-${this.nextSuiteSeq}`,
      suiteName: check.suiteName,
      reviewerName: check.reviewerName,
      selectorChaosActive: check.selectorChaosActive,
      healedLocatorsCount: check.healedLocatorsCount,
      totalLocatorsCount: check.totalLocatorsCount,
      cartItemsSummary: check.cartItemsSummary,
      cartSubtotalUsd: check.cartSubtotalUsd,
      generatedPlaywrightSpec: check.auditUsed.generatedPlaywrightSpec,
    };
    this.nextSuiteSeq += 1;
    this.latestAudit = check.auditUsed;
    this.committedSuites.unshift(receipt);
    this.version += 1;
    this.render();
    return {
      ok: true,
      receipt,
      version: this.version,
    };
  }

  setFilter(query) {
    this.filterQuery = String(query || "");
    this.render();
  }

  bindDom() {
    if (typeof document === "undefined") {
      return;
    }
    const chaosBtn = document.querySelector("#toggle-chaos-btn");
    if (chaosBtn) {
      chaosBtn.addEventListener("click", () => {
        this.setSelectorChaos(!this.selectorChaosEnabled);
      });
    }
    const auditBtn = document.querySelector("#run-audit-btn");
    if (auditBtn) {
      auditBtn.addEventListener("click", () => {
        const goalInput = document.querySelector("#flow-goal-input");
        const goal =
          (goalInput && goalInput.value.trim()) ||
          "Verify Chaos Shop search, add-to-cart, and regression commit controls";
        this.runSelfHealingAudit(goal);
      });
    }
    const searchInput = document.querySelector("[data-vf-control='catalog-filter']");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        this.setFilter(e.target.value);
      });
    }
    const commitForm = document.querySelector("#commit-suite-form");
    if (commitForm) {
      commitForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const suiteInput = document.querySelector("#suite-name-input");
        const reviewerInput = document.querySelector("#reviewer-name-input");
        const feedback = document.querySelector("#commit-feedback");
        const result = this.commitRegressionSuite({
          suiteName: suiteInput ? suiteInput.value : "",
          reviewerName: reviewerInput ? reviewerInput.value : "",
          expectedVersion: this.version,
        });
        if (feedback) {
          feedback.textContent = result.ok
            ? `Committed ${result.receipt.suiteId} (${result.receipt.healedLocatorsCount}/${result.receipt.totalLocatorsCount} healed locators).`
            : result.reason;
          feedback.dataset.status = result.ok ? "ok" : "error";
        }
      });
    }
    this.render();
  }

  render() {
    if (typeof document === "undefined") {
      return;
    }
    const root = document.querySelector("#veriflow-workbench");
    if (!root) {
      return;
    }

    const chaosBadge = document.querySelector("#chaos-status-badge");
    if (chaosBadge) {
      chaosBadge.textContent = this.selectorChaosEnabled
        ? "CHAOS ACTIVE: CSS IDs Mutated"
        : "DOM HEALTHY: Canonical CSS IDs";
      chaosBadge.dataset.chaos = this.selectorChaosEnabled ? "on" : "off";
    }

    const chaosBtn = document.querySelector("#toggle-chaos-btn");
    if (chaosBtn) {
      chaosBtn.textContent = this.selectorChaosEnabled
        ? "Restore Canonical CSS Selectors"
        : "Break UI Selectors (Chaos Toggle)";
    }

    const searchInput = document.querySelector("[data-vf-control='catalog-filter']");
    if (searchInput) {
      if (this.selectorChaosEnabled) {
        searchInput.removeAttribute("id");
        searchInput.setAttribute("data-chaos-uid", "mut_input_filter_x9");
      } else {
        searchInput.id = "catalog-search-input";
        searchInput.removeAttribute("data-chaos-uid");
      }
    }

    const commitBtn = document.querySelector("[data-vf-control='commit-suite']");
    if (commitBtn) {
      if (this.selectorChaosEnabled) {
        commitBtn.removeAttribute("id");
        commitBtn.setAttribute("data-chaos-uid", "mut_submit_suite_z3");
      } else {
        commitBtn.id = "commit-suite-btn";
        commitBtn.removeAttribute("data-chaos-uid");
      }
    }

    const catalogGrid = document.querySelector("#catalog-grid");
    if (catalogGrid) {
      catalogGrid.textContent = "";
      const q = this.filterQuery.trim().toLowerCase();
      const filtered = VeriFlowData.CATALOG.filter(
        (p) =>
          !q ||
          p.name.toLowerCase().includes(q) ||
          p.category.toLowerCase().includes(q) ||
          p.id.toLowerCase().includes(q)
      );
      for (const item of filtered) {
        const card = document.createElement("article");
        card.className = "product-card";

        const meta = document.createElement("div");
        meta.className = "product-meta";
        meta.textContent = `${item.id} · ${item.category}`;

        const title = document.createElement("h3");
        title.textContent = item.name;

        const price = document.createElement("p");
        price.className = "product-price";
        price.textContent = `$${item.priceUsd}`;

        const selLine = document.createElement("code");
        selLine.className = "selector-pill";
        selLine.textContent = this.selectorChaosEnabled
          ? item.chaosSelector
          : item.canonicalSelector;

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-primary";
        btn.setAttribute("aria-label", item.ariaLabel);
        if (this.selectorChaosEnabled) {
          btn.setAttribute("data-chaos-uid", item.chaosSelector.slice(17, -2));
        } else {
          btn.id = item.canonicalSelector.slice(1);
        }
        btn.textContent = "Add to Sandbox Cart";
        btn.addEventListener("click", () => {
          this.addCartItem(item.id, 1);
        });

        card.append(meta, title, price, selLine, btn);
        catalogGrid.append(card);
      }
    }

    const cartBox = document.querySelector("#cart-summary-box");
    if (cartBox) {
      cartBox.textContent = "";
      if (this.cart.length === 0) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "Sandbox cart is empty. Add products manually or ask the VeriFlow assistant.";
        cartBox.append(empty);
      } else {
        const list = document.createElement("ul");
        list.className = "cart-list";
        for (const item of this.cart) {
          const prod = VeriFlowData.findProduct(item.id);
          const li = document.createElement("li");
          const label = document.createElement("span");
          label.textContent = `${item.quantity}x ${prod ? prod.name : item.id} ($${prod ? prod.priceUsd * item.quantity : 0})`;
          const rm = document.createElement("button");
          rm.type = "button";
          rm.className = "btn-ghost";
          rm.textContent = "Remove";
          rm.addEventListener("click", () => {
            this.setCartQuantity(item.id, 0);
          });
          li.append(label, rm);
          list.append(li);
        }
        const total = document.createElement("p");
        total.className = "cart-total";
        total.textContent = `Subtotal: $${this.cartSubtotalUsd()} (State v${this.version})`;
        cartBox.append(list, total);
      }
    }

    const auditPanel = document.querySelector("#audit-output-box");
    if (auditPanel) {
      auditPanel.textContent = "";
      if (!this.latestAudit) {
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent =
          "No self-healing audit run yet. Toggle Chaos Mode and run an audit (or ask the assistant) to inspect live ARIA locator recovery and Playwright spec codegen.";
        auditPanel.append(p);
      } else {
        const summary = document.createElement("p");
        summary.className = "audit-headline";
        summary.textContent = `${this.latestAudit.auditId}: Checked ${this.latestAudit.totalLocatorsChecked} locators · Self-healed ${this.latestAudit.selfHealedCount} broken CSS IDs (${this.latestAudit.recoveryRatePercent}% recovery)`;
        const pre = document.createElement("pre");
        pre.className = "code-block";
        pre.textContent = this.latestAudit.generatedPlaywrightSpec;
        auditPanel.append(summary, pre);
      }
    }

    const committedBox = document.querySelector("#committed-suites-box");
    if (committedBox) {
      committedBox.textContent = "";
      for (const s of this.committedSuites) {
        const item = document.createElement("div");
        item.className = "suite-receipt";
        item.textContent = `${s.suiteId} · "${s.suiteName}" reviewed by ${s.reviewerName} · ${s.healedLocatorsCount}/${s.totalLocatorsCount} healed · Cart: ${s.cartItemsSummary} ($${s.cartSubtotalUsd})`;
        committedBox.append(item);
      }
    }
  }
}

export class App {
  static page = new VeriFlowPage();
}

if (typeof window !== "undefined") {
  App.page.bindDom();
}
