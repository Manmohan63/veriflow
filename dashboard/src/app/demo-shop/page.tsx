import React from "react";
import ChaosShopClient from "@/components/ChaosShopClient";
import { readChaosState } from "@/lib/chaos-store";

export const dynamic = "force-dynamic";

interface DemoShopPageProps {
  searchParams?: { chaos?: string };
}

export default function DemoShopPage({ searchParams }: DemoShopPageProps) {
  const serverState = readChaosState();
  const forceChaosParam = searchParams?.chaos;
  const effectiveState =
    forceChaosParam === "1" || forceChaosParam === "true"
      ? { ...serverState, enabled: true }
      : forceChaosParam === "0" || forceChaosParam === "false"
      ? { ...serverState, enabled: false }
      : serverState;

  return <ChaosShopClient initialChaosState={effectiveState} />;
}
