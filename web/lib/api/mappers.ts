import type { OverviewData, ActivityPoint, Call, CallStatus, LiveCallDetail } from "@/lib/types";
import type { RealCall, RealCallDetail, RealLiveCall, RealOverview } from "./schemas";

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
