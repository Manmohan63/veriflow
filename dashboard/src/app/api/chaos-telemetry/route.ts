import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function POST() {
  return NextResponse.json(
    {
      error: "Simulated Chaos Telemetry Collector 502 Bad Gateway",
      code: "CHAOS_BEACON_FAILURE",
    },
    { status: 502 }
  );
}
