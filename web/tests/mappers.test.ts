import { describe, expect, it } from "vitest";

import {
  mapCallStatus,
  mapRealCall,
  mapRealCallDetail,
  mapRealLiveCall,
  mapRealOverview,
} from "@/lib/api/mappers";

describe("mapRealOverview", () => {
  it("maps a real overview read model to the frontend shape", () => {
    const out = mapRealOverview({
      calls_today: 87,
      answer_rate_pct: 98.8,
      appointments_today: 14,
      leads_today: 21,
      live_calls: 3,
      deltas: { calls: 12.0, answer_rate: 1.4, appointments: 23.0, leads: 9.0 },
      activity: [
        { hour: 8, calls: 12, answered: 12, appointments: 2 },
        { hour: 16, calls: 18, answered: 14, appointments: 3 },
      ],
    });

    expect(out.callsToday).toBe(87);
    expect(out.kpis).toHaveLength(4);
    expect(out.kpis[0]!.value).toBe("87");
    expect(out.kpis[1]!.value).toBe("98.8%");
    expect(out.activity).toHaveLength(2);
    expect(out.activity[0]!.label).toBe("08:00");
    expect(out.activity[0]!.calls).toBe(12);
    expect(out.accomplishments).toEqual([]);
    expect(out.attention).toEqual([]);
    expect(out.liveCalls).toEqual([]);
  });

  it("handles null answer rate", () => {
    const out = mapRealOverview({
      calls_today: 0,
      answer_rate_pct: null,
      appointments_today: 0,
      leads_today: 0,
      live_calls: 0,
      deltas: { calls: null, answer_rate: null, appointments: null, leads: null },
      activity: [],
    });
    expect(out.kpis[1]!.value).toBe("—");
    expect(out.kpis[0]!.delta).toBe(0);
  });
});

describe("mapCallStatus", () => {
  it("maps backend status strings to frontend status", () => {
    expect(mapCallStatus("ENDED")).toBe("completed");
    expect(mapCallStatus("FAILED")).toBe("failed");
    expect(mapCallStatus("ACTIVE")).toBe("live");
    expect(mapCallStatus("TRANSFERRING")).toBe("live");
    expect(mapCallStatus("RINGING")).toBe("live");
    expect(mapCallStatus("UNKNOWN")).toBe("completed");
  });
});

describe("mapRealCall", () => {
  it("maps a real call to the frontend call shape", () => {
    const out = mapRealCall({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      status: "ENDED",
      direction: "inbound",
      caller_phone_e164: "+919845011223",
      caller_name: "Sarah Johnson",
      started_at: "2026-08-30T10:00:00Z",
      duration_seconds: 42,
      outcome: "appointment_booked",
      summary: "Booked a checkup",
    });
    expect(out.callerName).toBe("Sarah Johnson");
    expect(out.status).toBe("completed");
    expect(out.durationSec).toBe(42);
    expect(out.startedAt).toBe("2026-08-30T10:00:00Z");
    expect(out.transcript).toEqual([]);
  });

  it("handles missing caller identity and null started_at", () => {
    const out = mapRealCall({ id: "b1300229-0512-4423-89bc-3d121b000549", status: "RINGING" });
    expect(out.callerName).toBe("Unknown caller");
    expect(out.status).toBe("live");
    expect(out.startedAt).toBeUndefined();
  });

  it("maps a detail with transcript into a single segment", () => {
    const out = mapRealCallDetail({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      status: "ENDED",
      transcript: "AI: hi",
    });
    expect(out.transcript).toHaveLength(1);
    expect(out.transcript[0]!.text).toBe("AI: hi");
  });
});

describe("mapRealLiveCall", () => {
  it("maps a live call with caller identity and elapsed", () => {
    const out = mapRealLiveCall({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      caller_name: "Sarah Johnson",
      caller_phone_e164: "+919845011223",
      status: "ACTIVE",
      started_at: "2026-08-30T10:00:00Z",
      elapsed_seconds: 83,
    });
    expect(out.callerName).toBe("Sarah Johnson");
    expect(out.elapsedSec).toBe(83);
    expect(out.startedAt).toBe("2026-08-30T10:00:00Z");
    expect(out.transcript).toEqual([]);
  });

  it("defaults missing caller identity", () => {
    const out = mapRealLiveCall({ id: "b1300229-0512-4423-89bc-3d121b000549", status: "RINGING", elapsed_seconds: 0 });
    expect(out.callerName).toBe("Unknown caller");
    expect(out.phone).toBe("");
  });
});
