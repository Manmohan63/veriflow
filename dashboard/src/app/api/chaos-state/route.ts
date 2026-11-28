import { NextResponse } from "next/server";
import { readChaosState, writeChaosState } from "@/lib/chaos-store";

export const dynamic = "force-dynamic";

export async function GET() {
  return NextResponse.json(readChaosState(), {
    headers: { "Cache-Control": "no-store" },
  });
}

export async function POST(request: Request) {
  const body = (await request.json().catch(() => ({}))) as {
    enabled?: boolean;
    rerollSeed?: boolean;
    simulateTelemetryGlitch?: boolean;
  };
  const updated = writeChaosState(body);
  return NextResponse.json(updated, {
    headers: { "Cache-Control": "no-store" },
  });
}
