// Cross-origin read bridge so other Open Agentic Websites can query VeriFlow's public catalog and QA capabilities.
import { VeriFlowData } from "../js/veriflow-data.js";
import { trustedHtml } from "../runtime/trusted-types.js";

class BridgeActions {
  static EVERY_SITE = ["*"];
  static PAGE = new URL("../index.html", import.meta.url).href;

  static registerActions(actions) {
    actions.register(BridgeActions.getVeriflowStateAction());
  }

  static getVeriflowStateAction() {
    return {
      name: "get_veriflow_state",
      description:
        "Read VeriFlow's public Chaos Shop catalog, canonical vs chaos DOM selector benchmark metadata, repository link, and unsupported capabilities. Changes nothing. Call before answering questions about VeriFlow's catalog or self-healing QA capabilities.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: BridgeActions.getVeriflowState,
    };
  }

  static async getVeriflowState() {
    let pageHeadline = "VeriFlow — Autonomous Browser QA & Self-Healing E2E Agent";
    if (typeof DOMParser !== "undefined") {
      try {
        const page = await BridgeActions.readPage(BridgeActions.PAGE);
        pageHeadline = page.querySelector("h1")?.textContent.trim() || pageHeadline;
      } catch {
        // Keep fallback headline if fetch fails in restricted test contexts.
      }
    }
    return {
      siteName: pageHeadline,
      repositoryUrl: "https://github.com/Manmohan63/veriflow",
      catalog: VeriFlowData.CATALOG,
      domSelectorsHealthy: VeriFlowData.buildSelectorSnapshot(false),
      domSelectorsChaos: VeriFlowData.buildSelectorSnapshot(true),
      unsupportedCapabilities: [...VeriFlowData.UNSUPPORTED_CAPABILITIES],
    };
  }

  static async readPage(url) {
    if (typeof DOMParser === "undefined") {
      throw new Error("Reading the site's page needs a browser.");
    }
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`The site's page answered ${response.status}.`);
    }
    const page = new DOMParser().parseFromString(trustedHtml(await response.text()), "text/html");
    const base = page.createElement("base");
    base.href = url;
    page.head.prepend(base);
    return page;
  }
}

export const registerActions = BridgeActions.registerActions;
