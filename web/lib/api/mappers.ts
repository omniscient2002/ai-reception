import type { OverviewData, ActivityPoint } from "@/lib/types";
import type { RealOverview } from "./schemas";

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
