"use client";

import * as React from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { cn } from "@/lib/utils";
import type { ActivityPoint } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

type Range = "today" | "7d" | "30d";

function mulberry32(seed: number) {
  return function () {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeSeries(days: number, seed: number, label: "day" | "date"): ActivityPoint[] {
  const rng = mulberry32(seed);
  const now = new Date();
  const out: ActivityPoint[] = [];
  for (let d = days - 1; d >= 0; d--) {
    const t = new Date(now);
    t.setDate(now.getDate() - d);
    const day = t.getDay();
    const weekend = day === 0 || day === 6;
    const base = weekend ? 22 : 58;
    const calls = Math.round(base + rng() * 28);
    const answered = Math.round(calls * (0.9 + rng() * 0.08));
    const appointments = Math.round(answered * (0.12 + rng() * 0.14));
    const labelText =
      label === "day"
        ? t.toLocaleDateString("en-IN", { weekday: "short" })
        : t.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
    out.push({
      time: t.toISOString(),
      label: labelText,
      calls,
      answered,
      appointments,
    });
  }
  return out;
}

function ChartTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ payload?: ActivityPoint; dataKey?: string; value?: number }>;
  label?: string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-pop">
      <div className="font-medium text-foreground">{label}</div>
      <div className="mt-1 space-y-0.5 text-muted-foreground">
        <div className="flex items-center gap-1.5">
          <span className="size-1.5 rounded-full bg-primary" />
          {row.calls} calls
        </div>
        <div className="flex items-center gap-1.5">
          <span className="size-1.5 rounded-full bg-success" />
          {row.answered} answered
        </div>
        <div className="flex items-center gap-1.5">
          <span className="size-1.5 rounded-full bg-muted-foreground/60" />
          {row.appointments} appointments
        </div>
      </div>
    </div>
  );
}

export function CallActivityChart({ today }: { today: ActivityPoint[] }) {
  const [range, setRange] = React.useState<Range>("today");

  const series = React.useMemo(() => {
    if (range === "today") return today;
    if (range === "7d") return makeSeries(7, 7, "day");
    return makeSeries(30, 30, "date");
  }, [range, today]);

  return (
    <Card className="flex flex-col">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle>Call activity</CardTitle>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Calls handled throughout the day
          </p>
        </div>
        <div className="flex items-center rounded-lg bg-secondary p-0.5">
          {(["today", "7d", "30d"] as Range[]).map((r) => (
            <button
              key={r}
              onClick={() => setRange(r)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                range === r
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {r === "today" ? "Today" : r === "7d" ? "7 days" : "30 days"}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="flex-1">
        <div className="h-[240px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={series} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
              <defs>
                <linearGradient id="fillCalls" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.22} />
                  <stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="fillAnswered" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="hsl(var(--success))" stopOpacity={0.16} />
                  <stop offset="100%" stopColor="hsl(var(--success))" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={false}
                tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
                interval="preserveStartEnd"
                minTickGap={24}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
                width={44}
                tickFormatter={(v: number) => String(v)}
              />
              <Tooltip content={<ChartTooltip />} cursor={{ stroke: "hsl(var(--border))" }} />
              <Area
                type="monotone"
                dataKey="answered"
                stroke="hsl(var(--success))"
                strokeWidth={1.5}
                fill="url(#fillAnswered)"
              />
              <Area
                type="monotone"
                dataKey="calls"
                stroke="hsl(var(--primary))"
                strokeWidth={2}
                fill="url(#fillCalls)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}
