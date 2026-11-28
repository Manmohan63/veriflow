import fs from "fs";
import path from "path";
import type { ChaosState } from "@/types/veriflow";

const STATE_FILE = path.join(process.cwd(), ".chaos-state.json");

const DEFAULT_CHAOS_STATE: ChaosState = {
  enabled: false,
  seed: "8f3a",
  simulateTelemetryGlitch: false,
  updatedAt: new Date().toISOString(),
};

declare global {
  // eslint-disable-next-line no-var
  var __veriflowChaosState: ChaosState | undefined;
}

function generateShortSeed(): string {
  return Math.floor(0x1000 + Math.random() * 0xefff).toString(16);
}

export function readChaosState(): ChaosState {
  try {
    if (fs.existsSync(STATE_FILE)) {
      const raw = fs.readFileSync(STATE_FILE, "utf-8");
      const parsed = JSON.parse(raw) as Partial<ChaosState>;
      const merged: ChaosState = {
        enabled: Boolean(parsed.enabled),
        seed: parsed.seed || DEFAULT_CHAOS_STATE.seed,
        simulateTelemetryGlitch: Boolean(parsed.simulateTelemetryGlitch),
        updatedAt: parsed.updatedAt || DEFAULT_CHAOS_STATE.updatedAt,
      };
      globalThis.__veriflowChaosState = merged;
      return merged;
    }
  } catch {
    // Fall back to in-memory default if disk read fails
  }
  return globalThis.__veriflowChaosState ?? DEFAULT_CHAOS_STATE;
}

export function writeChaosState(patch: {
  enabled?: boolean;
  rerollSeed?: boolean;
  simulateTelemetryGlitch?: boolean;
}): ChaosState {
  const current = readChaosState();
  const nextEnabled = patch.enabled !== undefined ? patch.enabled : current.enabled;
  const shouldRollSeed =
    Boolean(patch.rerollSeed) || (!current.enabled && nextEnabled);

  const updated: ChaosState = {
    enabled: nextEnabled,
    seed: shouldRollSeed ? generateShortSeed() : current.seed,
    simulateTelemetryGlitch:
      patch.simulateTelemetryGlitch !== undefined
        ? patch.simulateTelemetryGlitch
        : current.simulateTelemetryGlitch,
    updatedAt: new Date().toISOString(),
  };

  globalThis.__veriflowChaosState = updated;
  try {
    fs.writeFileSync(STATE_FILE, JSON.stringify(updated, null, 2), "utf-8");
  } catch {
    // Ignore read-only filesystem environments
  }
  return updated;
}
