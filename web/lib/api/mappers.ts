import type {
  OverviewData,
  ActivityPoint,
  Call,
  CallStatus,
  LiveCallDetail,
  AnalyticsData,
  Kpi,
  SeriesPoint,
  Appointment,
  AppointmentStatus,
  Customer,
  Conversation,
  Channel,
  InboxMessage,
  TeamMember,
  TeamRole,
  PhoneNumber,
  BillingData,
  SettingsData,
  Integration,
  ReceptionistConfig,
  TestResult,
} from "@/lib/types";
import { formatInr } from "@/lib/format";
import type {
  RealAnalytics,
  RealAppointment,
  RealBilling,
  RealCall,
  RealCallDetail,
  RealConversation,
  RealConversationDetail,
  RealCustomer,
  RealIntegration,
  RealLiveCall,
  RealOverview,
  RealPhoneNumber,
  RealReceptionistConfig,
  RealSettings,
  RealTeamMember,
  RealTestResult,
} from "./schemas";

function pct(value: number | null): string {
  return value == null ? "—" : `${value}%`;
}

function delta(value: number | null): number {
  return value ?? 0;
}

export function mapRealOverview(real: RealOverview): OverviewData {
  const activity: ActivityPoint[] = real.activity.map((a) => ({
    time: "",
    label: `${String(a.hour).padStart(2, "0")}:00`,
    calls: a.calls,
    answered: a.answered,
    appointments: a.appointments,
  }));

  return {
    greeting: "",
    callsToday: real.calls_today,
    receptionistStatus: real.live_calls > 0 ? "live" : "live",
    kpis: [
      {
        id: "calls",
        label: "Calls",
        value: String(real.calls_today),
        delta: delta(real.deltas.calls),
        deltaLabel: "vs yesterday",
        positiveIsGood: true,
      },
      {
        id: "answer",
        label: "Answer rate",
        value: pct(real.answer_rate_pct),
        delta: delta(real.deltas.answer_rate),
        deltaLabel: "vs yesterday",
        positiveIsGood: true,
      },
      {
        id: "appointments",
        label: "Appointments",
        value: String(real.appointments_today),
        delta: delta(real.deltas.appointments),
        deltaLabel: "vs yesterday",
        positiveIsGood: true,
      },
      {
        id: "leads",
        label: "Leads",
        value: String(real.leads_today),
        delta: delta(real.deltas.leads),
        deltaLabel: "vs yesterday",
        positiveIsGood: true,
      },
    ],
    activity,
    accomplishments: [],
    attention: [],
    liveCalls: [],
  };
}

const CALL_STATUS_MAP: Record<string, CallStatus> = {
  ENDED: "completed",
  FAILED: "failed",
  MISSED: "missed",
  VOICEMAIL: "voicemail",
  TRANSFERRED: "transferred",
  RINGING: "live",
  ACTIVE: "live",
  TRANSFERRING: "live",
  ENDING: "live",
};

export function mapCallStatus(status: string): CallStatus {
  return CALL_STATUS_MAP[status] ?? "completed";
}

export function mapRealCall(real: RealCall): Call {
  return {
    id: real.id,
    callerName: real.caller_name ?? "Unknown caller",
    callerPhone: real.caller_phone_e164 ?? "",
    direction: real.direction === "outbound" ? "outbound" : "inbound",
    status: mapCallStatus(real.status),
    intent: real.outcome ?? "General question",
    sentiment: "neutral",
    durationSec: real.duration_seconds ?? 0,
    startedAt: real.started_at ?? undefined,
    summary: real.summary ?? "",
    outcomeLabel: real.outcome ?? undefined,
    transcript: [],
    events: [],
    actions: [],
    tags: [],
    waveform: [],
  };
}

export function mapRealCallDetail(real: RealCallDetail): Call {
  const call = mapRealCall(real);
  if (real.transcript) {
    call.transcript = [
      { id: "t0", speaker: "ai", text: real.transcript, startMs: 0, endMs: 1000 },
    ];
  }
  return call;
}

export function mapRealLiveCall(real: RealLiveCall): LiveCallDetail {
  return {
    id: real.id,
    callerName: real.caller_name ?? "Unknown caller",
    phone: real.caller_phone_e164 ?? "",
    intent: "In progress",
    sentiment: "neutral",
    elapsedSec: real.elapsed_seconds,
    startedAt: real.started_at ?? undefined,
    status: "ai_processing",
    transcript: [],
    actions: [],
  };
}

function kpi(id: string, label: string, value: string, delta: number | null, positiveIsGood = true): Kpi {
  return {
    id,
    label,
    value,
    delta: delta ?? 0,
    deltaLabel: "vs prior 30 days",
    positiveIsGood,
  };
}

export function mapRealAnalytics(real: RealAnalytics): AnalyticsData {
  const trend: SeriesPoint[] = real.calls_trend.map((p) => ({ label: p.label, value: p.calls }));
  const funnel: SeriesPoint[] = real.funnel.map((p) => ({ label: p.label, value: p.value }));
  const revenue = formatInr(Math.round(real.revenue_paise / 100));

  return {
    business: {
      kpis: [
        kpi("calls", "Total calls", String(real.calls_total), real.calls_delta_pct),
        kpi("appointments", "Appointments", String(real.appointments_total), real.appointments_delta_pct),
        {
          id: "conversion",
          label: "Call → booking",
          value: real.conversion_pct == null ? "—" : `${real.conversion_pct}%`,
          delta: 0,
          deltaLabel: "vs prior 30 days",
          positiveIsGood: true,
        },
        kpi("revenue", "Revenue opportunity", revenue, null),
      ],
      callsTrend: trend,
      funnel,
      byIntent: [],
    },
    quality: {
      kpis: [
        {
          id: "failed",
          label: "Failed actions",
          value: String(real.failed_actions),
          delta: 0,
          deltaLabel: "prior 30 days",
          positiveIsGood: false,
        },
        {
          id: "latency",
          label: "Avg tool latency",
          value: real.avg_tool_latency_ms == null ? "—" : `${real.avg_tool_latency_ms}ms`,
          delta: 0,
          deltaLabel: "prior 30 days",
          positiveIsGood: false,
        },
      ],
      accuracyTrend: [],
      resolution: [],
      latency: [],
    },
  };
}

const APPOINTMENT_STATUS_MAP: Record<string, AppointmentStatus> = {
  CONFIRMED: "confirmed",
  PENDING: "pending",
  CANCELLED: "cancelled",
  RESCHEDULED: "rescheduled",
  COMPLETED: "completed",
};

export function mapAppointmentStatus(status: string): AppointmentStatus {
  return APPOINTMENT_STATUS_MAP[status] ?? "confirmed";
}

export function mapRealAppointment(real: RealAppointment): Appointment {
  return {
    id: real.id,
    customerName: real.customer_name ?? "Customer",
    customerId: "",
    type: real.service_name ?? "Appointment",
    startAt: real.start_at,
    endAt: real.end_at,
    status: mapAppointmentStatus(real.status),
    bookedBy: real.booked_by === "ai" ? "ai" : "manual",
    confirmationStatus: real.confirmation_status === "sent" ? "sent" : "pending",
    doctor: real.doctor_name ?? "",
  };
}

export function mapRealCustomer(real: RealCustomer): Customer {
  return {
    id: real.id,
    name: real.name,
    phone: real.phone_e164,
    isNew: false,
    status: "active",
    calls: real.calls_count ?? 0,
    appointments: real.appointments_count ?? 0,
    value: "—",
    lastContact: real.created_at ?? "",
    createdAt: real.created_at ?? "",
    tags: [],
    notes: real.notes ?? "",
    followUps: [],
    activity: [],
  };
}

function mapChannel(channel: string): Channel {
  if (channel === "whatsapp") return "whatsapp";
  if (channel === "voicemail") return "voicemail";
  return "sms";
}

export function mapRealConversation(real: RealConversation): Conversation {
  return {
    id: real.id,
    customerName: real.customer_name ?? "Unknown",
    phone: real.customer_phone ?? "",
    channel: mapChannel(real.channel),
    status: real.status === "resolved" ? "resolved" : "open",
    unread: false,
    lastAt: real.ended_at ?? real.started_at ?? "",
    preview: "",
    messages: [],
  };
}

export function mapRealConversationDetail(real: RealConversationDetail): Conversation {
  const conversation = mapRealConversation(real);
  const messages: InboxMessage[] = real.messages.map((m) => ({
    id: m.id,
    from: m.direction === "inbound" ? "customer" : "business",
    body: m.body ?? "",
    at: m.created_at ?? "",
  }));
  if (real.transcript) {
    messages.unshift({
      id: `${real.id}-transcript`,
      from: "business",
      body: real.transcript,
      at: real.started_at ?? "",
    });
  }
  conversation.messages = messages;
  return conversation;
}

const LANG_LABELS: Record<string, string> = {
  "en-IN": "English",
  en: "English",
  hi: "Hindi",
  ta: "Tamil",
  te: "Telugu",
  kn: "Kannada",
  mr: "Marathi",
  bn: "Bengali",
};

function langLabel(code: string): string {
  return LANG_LABELS[code] ?? code;
}

export function mapRealTeamMember(real: RealTeamMember): TeamMember {
  return {
    id: real.id,
    name: real.name,
    email: real.email ?? "",
    role: real.role as TeamRole,
    status: real.status === "active" ? "active" : "invited",
    lastActive: "",
  };
}

export function mapRealPhoneNumber(real: RealPhoneNumber): PhoneNumber {
  const status = real.status === "pending" ? "pending" : real.status === "failed" ? "failed" : "active";
  return {
    id: real.id,
    number: real.number,
    business: real.business ?? "Unassigned",
    status,
    source: real.provider,
  };
}

export function mapRealBilling(real: RealBilling): BillingData {
  return {
    plan: real.plan.charAt(0).toUpperCase() + real.plan.slice(1),
    price: "—",
    billingCycle: "per month",
    minutesUsed: Math.round(real.minutes_used),
    minutesIncluded: 0,
    messagesUsed: 0,
    messagesIncluded: 0,
    invoices: real.invoices.map((inv) => ({
      id: inv.id,
      date: inv.issued_at ?? "",
      amount: formatInr(Math.round(inv.amount_paise / 100)),
      status: inv.status === "paid" ? "paid" : inv.status === "overdue" ? "overdue" : "open",
    })),
  };
}

export function mapRealSettings(real: RealSettings): SettingsData {
  return {
    businessName: real.business_name ?? real.tenant_name ?? "",
    address: "",
    timezone: real.timezone ?? "Asia/Kolkata",
    currency: real.currency ?? "INR",
    email: "",
    phone: real.phone ?? "",
    notifications: [],
  };
}

export function mapRealIntegration(real: RealIntegration): Integration {
  return {
    id: real.id,
    name: real.provider.charAt(0).toUpperCase() + real.provider.slice(1),
    description: real.calendar_id,
    category: "calendar",
    connected: real.status === "active",
    icon: "calendar",
    lastSync: real.conflict_mode,
  };
}

export function mapRealReceptionistConfig(real: RealReceptionistConfig): ReceptionistConfig {
  return {
    name: real.name,
    status: real.status === "active" ? "live" : "offline",
    personality: real.persona ? [real.persona] : ["Friendly"],
    voice: { id: "default", name: "Default", language: "Indian English", gender: "female" },
    languages: real.languages.map((code) => ({ code, label: langLabel(code), enabled: true })),
    skills: [
      { id: "answer-questions", label: "Answer questions", enabled: true },
      { id: "book-appointments", label: "Book appointments", enabled: true },
      { id: "reschedule", label: "Reschedule", enabled: true },
      { id: "take-messages", label: "Take messages", enabled: true },
      { id: "transfer-calls", label: "Transfer calls", enabled: true },
      { id: "capture-leads", label: "Capture leads", enabled: true },
    ],
    businessHours: real.business_hours.map((d) => ({
      day: d.day,
      open: d.open,
      ranges: d.ranges.map((r) => ({ start: r.start, end: r.end })),
    })),
    transferRules: real.handoff_number ? [`Transfer to ${real.handoff_number}`] : [],
    afterHours: { behavior: "Take a message", actions: [] },
  };
}

export function mapRealTestResultToTestResult(real: RealTestResult): TestResult {
  return {
    score: real.score,
    summary: real.summary ?? "",
    checks: real.checks.map((c) => ({ label: c.name, passed: c.status === "PASS" })),
    issues: real.checks
      .filter((c) => c.status !== "PASS")
      .map((c) => ({
        title: c.name,
        detail: typeof c.actual === "string" ? c.actual : JSON.stringify(c.actual ?? c.expected ?? ""),
      })),
    transcript: (real.transcript ?? []).map((t, i) => ({
      id: `t${i}`,
      speaker: (t.speaker === "ai" ? "ai" : "caller") as "ai" | "caller",
      text: t.text,
      startMs: i * 1000,
      endMs: i * 1000 + 1000,
    })),
  };
}
