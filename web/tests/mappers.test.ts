import { describe, expect, it } from "vitest";

import { mapRealOverview } from "@/lib/api/mappers";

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
