import type { AnalyticsData, SeriesPoint } from "@/lib/types";

function trend(n: number, base: number, jitter: number, seed: number): SeriesPoint[] {
  const out: SeriesPoint[] = [];
  for (let i = 0; i < n; i++) {
    const t = new Date(Date.now() - (n - 1 - i) * 86_400_000);
    out.push({
      label: t.toLocaleDateString("en-IN", { day: "numeric", month: "short" }),
      value: Math.max(0, Math.round(base + Math.sin((i + seed) / 2) * jitter + (i - n / 2) * 0.8)),
    });
  }
  return out;
}

export const analytics: AnalyticsData = {
  business: {
    kpis: [
      { id: "calls", label: "Total calls", value: "1,248", delta: 12, deltaLabel: "vs last month", positiveIsGood: true },
      { id: "appointments", label: "Appointments", value: "214", delta: 23, deltaLabel: "vs last month", positiveIsGood: true },
      { id: "conversion", label: "Call → booking", value: "34%", delta: 6, deltaLabel: "vs last month", positiveIsGood: true },
      { id: "revenue", label: "Revenue opportunity", value: "₹4.2L", delta: 18, deltaLabel: "vs last month", positiveIsGood: true },
    ],
    callsTrend: trend(14, 78, 22, 1),
    funnel: [
      { label: "Calls received", value: 1248 },
      { label: "Answered", value: 1211 },
      { label: "Intent resolved", value: 987 },
      { label: "Bookings", value: 214 },
    ],
    byIntent: [
      { label: "Booking", value: 421 },
      { label: "Questions", value: 342 },
      { label: "Reschedule", value: 156 },
      { label: "Leads", value: 128 },
      { label: "Transfer", value: 98 },
      { label: "Other", value: 103 },
    ],
  },
  quality: {
    kpis: [
      { id: "accuracy", label: "Answer accuracy", value: "96.2%", delta: 2.1, deltaLabel: "vs last week", positiveIsGood: true },
      { id: "completion", label: "Task completion", value: "98.4%", delta: 0.8, deltaLabel: "vs last week", positiveIsGood: true },
      { id: "unresolved", label: "Unresolved questions", value: "23", delta: -8, deltaLabel: "vs last week", positiveIsGood: false },
      { id: "latency", label: "Avg response latency", value: "0.9s", delta: -14, deltaLabel: "vs last week", positiveIsGood: false },
    ],
    accuracyTrend: trend(14, 93, 2.5, 3).map((p) => ({
      ...p,
      value: Math.min(100, p.value),
      value2: Math.min(100, p.value - 2),
    })),
    resolution: [
      { label: "Answered", value: 96 },
      { label: "Needs follow-up", value: 3 },
      { label: "Failed", value: 1 },
    ],
    latency: trend(14, 1.1, 0.4, 5).map((p) => ({ ...p, value: Math.max(0.4, Number(p.value.toFixed(1))) })),
  },
};
