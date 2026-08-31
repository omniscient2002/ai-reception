import { describe, expect, it } from "vitest";

import {
  mapAppointmentStatus,
  mapCallStatus,
  mapRealAnalytics,
  mapRealAppointment,
  mapRealBilling,
  mapRealCall,
  mapRealCallDetail,
  mapRealConversation,
  mapRealConversationDetail,
  mapRealCustomer,
  mapRealIntegration,
  mapRealLiveCall,
  mapRealOverview,
  mapRealPhoneNumber,
  mapRealReceptionistConfig,
  mapRealTeamMember,
  mapRealTestResultToTestResult,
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

describe("mapRealAnalytics", () => {
  const real = {
    period_days: 30,
    calls_total: 1248,
    calls_delta_pct: 12.0,
    appointments_total: 214,
    appointments_delta_pct: 23.0,
    conversion_pct: 17.1,
    revenue_paise: 420000,
    failed_actions: 3,
    avg_tool_latency_ms: 420.0,
    calls_trend: [{ label: "Aug 1", calls: 78 }],
    funnel: [
      { label: "Calls received", value: 1248 },
      { label: "Answered", value: 1211 },
      { label: "Bookings", value: 214 },
    ],
  };

  it("maps business KPIs and revenue to INR", () => {
    const out = mapRealAnalytics(real);
    expect(out.business.kpis).toHaveLength(4);
    expect(out.business.kpis[0]!.value).toBe("1248");
    expect(out.business.kpis[3]!.value).toBe("₹4,200");
    expect(out.business.callsTrend[0]!.value).toBe(78);
    expect(out.business.funnel).toHaveLength(3);
    expect(out.business.byIntent).toEqual([]);
  });

  it("maps operational quality metrics and empty AI-quality series", () => {
    const out = mapRealAnalytics(real);
    expect(out.quality.kpis).toHaveLength(2);
    expect(out.quality.kpis[0]!.value).toBe("3");
    expect(out.quality.accuracyTrend).toEqual([]);
    expect(out.quality.resolution).toEqual([]);
  });
});

describe("mapAppointmentStatus", () => {
  it("maps backend statuses", () => {
    expect(mapAppointmentStatus("CONFIRMED")).toBe("confirmed");
    expect(mapAppointmentStatus("CANCELLED")).toBe("cancelled");
    expect(mapAppointmentStatus("RESCHEDULED")).toBe("rescheduled");
    expect(mapAppointmentStatus("SOMETHING")).toBe("confirmed");
  });
});

describe("mapRealAppointment", () => {
  it("maps an enriched appointment", () => {
    const out = mapRealAppointment({
      id: "26d21885-3e89-41b0-90ca-b3e95bd70110",
      status: "CONFIRMED",
      start_at: "2026-08-31T05:00:00Z",
      end_at: "2026-08-31T05:30:00Z",
      customer_name: "Sarah Johnson",
      service_name: "General Checkup",
      doctor_name: "Dr Mehta",
      booked_by: "ai",
      confirmation_status: "sent",
    });
    expect(out.customerName).toBe("Sarah Johnson");
    expect(out.type).toBe("General Checkup");
    expect(out.doctor).toBe("Dr Mehta");
    expect(out.bookedBy).toBe("ai");
    expect(out.status).toBe("confirmed");
    expect(out.confirmationStatus).toBe("sent");
  });
});

describe("mapRealCustomer", () => {
  it("maps a customer with counts", () => {
    const out = mapRealCustomer({
      id: "72f7bad4-23d1-43ea-b70f-1be1c1299ac7",
      name: "Sanjay",
      phone_e164: "+918639388360",
      created_at: "2026-08-20T00:00:00Z",
      notes: null,
      calls_count: 3,
      appointments_count: 1,
    });
    expect(out.name).toBe("Sanjay");
    expect(out.calls).toBe(3);
    expect(out.appointments).toBe(1);
    expect(out.value).toBe("—");
    expect(out.tags).toEqual([]);
  });
});

describe("mapRealConversation", () => {
  it("maps a conversation list item", () => {
    const out = mapRealConversation({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      customer_name: "Sarah Johnson",
      customer_phone: "+919845011223",
      channel: "phone",
      status: "resolved",
    });
    expect(out.customerName).toBe("Sarah Johnson");
    expect(out.channel).toBe("sms");
    expect(out.status).toBe("resolved");
    expect(out.messages).toEqual([]);
  });

  it("maps a detail with messages and transcript", () => {
    const out = mapRealConversationDetail({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      customer_name: "Sarah Johnson",
      channel: "phone",
      status: "resolved",
      transcript: "AI: hi",
      messages: [
        { id: "b1300229-0512-4423-89bc-3d121b000001", direction: "outbound", body: "Confirmed", channel: "sms", created_at: "2026-08-30T00:00:00Z" },
      ],
    });
    expect(out.messages).toHaveLength(2);
    expect(out.messages[0]!.body).toBe("AI: hi");
  });
});

describe("workspace mappers", () => {
  it("maps a team member with role and status", () => {
    const out = mapRealTeamMember({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      user_id: "b1300229-0512-4423-89bc-3d121b000550",
      name: "Meera Iyer",
      email: "meera@smilecare.in",
      role: "admin",
      status: "active",
    });
    expect(out.role).toBe("admin");
    expect(out.status).toBe("active");
    expect(out.name).toBe("Meera Iyer");
  });

  it("maps a phone number", () => {
    const out = mapRealPhoneNumber({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      number: "+91 40482 17451",
      provider: "Exotel",
      status: "active",
      business: "SmileCare Dental",
    });
    expect(out.status).toBe("active");
    expect(out.source).toBe("Exotel");
  });

  it("maps billing with invoices to INR", () => {
    const out = mapRealBilling({
      plan: "growth",
      status: "active",
      minutes_used: 1840,
      invoices: [{ id: "b1300229-0512-4423-89bc-3d121b000549", amount_paise: 499900, status: "paid", issued_at: "2026-08-01T00:00:00Z" }],
    });
    expect(out.plan).toBe("Growth");
    expect(out.minutesUsed).toBe(1840);
    expect(out.invoices[0]!.amount).toBe("₹4,999");
  });

  it("maps receptionist config business hours", () => {
    const out = mapRealReceptionistConfig({
      name: "Asha",
      persona: "friendly receptionist",
      languages: ["en-IN", "hi"],
      handoff_number: null,
      status: "active",
      business_hours: [
        { day: "Monday", open: true, ranges: [{ start: "09:00", end: "13:00" }] },
        { day: "Sunday", open: false, ranges: [] },
      ],
      services: [{ name: "General Checkup", duration_min: 20, price_paise: 50000 }],
    });
    expect(out.name).toBe("Asha");
    expect(out.status).toBe("live");
    expect(out.languages).toHaveLength(2);
    expect(out.businessHours[0]!.open).toBe(true);
    expect(out.businessHours[1]!.open).toBe(false);
  });

  it("maps an integration", () => {
    const out = mapRealIntegration({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      provider: "google",
      status: "active",
      calendar_id: "primary",
      conflict_mode: "ADVISORY",
    });
    expect(out.connected).toBe(true);
    expect(out.name).toBe("Google");
  });

  it("maps a real test result", () => {
    const out = mapRealTestResultToTestResult({
      overall: "FAILED",
      score: 50,
      checks: [
        { name: "response_produced", status: "PASS", expected: "a reply", actual: "hi" },
        { name: "expected_tool_selected", status: "FAIL", expected: "check_availability", actual: [] },
      ],
      transcript: [
        { speaker: "caller", text: "book please" },
        { speaker: "ai", text: "sure" },
      ],
    });
    expect(out.score).toBe(50);
    expect(out.checks).toHaveLength(2);
    expect(out.checks[1]!.passed).toBe(false);
    expect(out.issues).toHaveLength(1);
    expect(out.transcript).toHaveLength(2);
  });
});
