"use client";

import * as React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealAnalytics } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { AnalyticsData, SeriesPoint } from "@/lib/types";
import { MetricCard } from "@/components/ui/metric-card";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";

function TrendTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ payload?: SeriesPoint; value?: number }>;
  label?: string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-pop">
      <div className="font-medium text-foreground">{label}</div>
      {payload.map((p, i) => (
        <div key={i} className="mt-0.5 flex items-center gap-1.5 text-muted-foreground">
          <span
            className="size-1.5 rounded-full"
            style={{ background: i === 0 ? "hsl(var(--primary))" : "hsl(var(--success))" }}
          />
          {p.value}
        </div>
      ))}
    </div>
  );
}

function TrendChart({ data, height = 220 }: { data: SeriesPoint[]; height?: number }) {
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
          <defs>
            <linearGradient id="anF" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.2} />
              <stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} minTickGap={28} />
          <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} width={44} />
          <Tooltip content={<TrendTooltip />} cursor={{ stroke: "hsl(var(--border))" }} />
          <Area type="monotone" dataKey="value" stroke="hsl(var(--primary))" strokeWidth={2} fill="url(#anF)" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

function BarSeries({ data, color }: { data: SeriesPoint[]; color: string }) {
  return (
    <div className="h-[220px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} />
          <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} width={44} />
          <Tooltip cursor={{ fill: "hsl(var(--secondary))" }} content={<TrendTooltip />} />
          <Bar dataKey="value" fill={color} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function Funnel({ data }: { data: SeriesPoint[] }) {
  const max = data[0]?.value ?? 1;
  return (
    <div className="space-y-2">
      {data.map((step, i) => {
        const width = (step.value / max) * 100;
        const prev = i === 0 ? step.value : data[i - 1]!.value;
        const pct = i === 0 ? 100 : Math.round((step.value / prev) * 100);
        return (
          <div key={step.label}>
            <div className="mb-1 flex items-center justify-between text-[12px]">
              <span className="font-medium text-foreground">{step.label}</span>
              <span className="text-muted-foreground tnum">
                {step.value.toLocaleString("en-IN")}
                {i > 0 && <span className="ml-1 text-muted-foreground/60">· {pct}%</span>}
              </span>
            </div>
            <div className="h-7 overflow-hidden rounded-md bg-secondary">
              <div
                className="flex h-full items-center rounded-md bg-primary/80 px-2 transition-all duration-500"
                style={{ width: `${width}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function AnalyticsPage() {
  const [data, setData] = React.useState<AnalyticsData | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.getAnalytics().then(mapRealAnalytics)
      : () => api.getAnalytics();
    load().then((d) => {
      if (active) setData(d);
    });
    return () => {
      active = false;
    };
  }, []);

  if (!data) {
    return (
      <div className="mx-auto max-w-[1200px] space-y-4 p-6">
        <Skeleton className="h-8 w-40" />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-[100px] rounded-xl" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Analytics</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">
          How your receptionist is performing, and how it&apos;s improving.
        </p>
      </div>

      <Tabs defaultValue="business" className="mt-5">
        <TabsList className="h-8 w-fit">
          <TabsTrigger value="business" className="h-6 px-3 text-[12px]">
            Business
          </TabsTrigger>
          <TabsTrigger value="quality" className="h-6 px-3 text-[12px]">
            AI quality
          </TabsTrigger>
        </TabsList>

        <TabsContent value="business" className="mt-0 space-y-4 pt-4">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {data.business.kpis.map((kpi) => (
              <MetricCard key={kpi.id} {...kpi} />
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader>
                <CardTitle>Calls over time</CardTitle>
                <p className="text-xs text-muted-foreground">Last 14 days</p>
              </CardHeader>
              <CardContent>
                <TrendChart data={data.business.callsTrend} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Conversion funnel</CardTitle>
                <p className="text-xs text-muted-foreground">Call to booking</p>
              </CardHeader>
              <CardContent>
                <Funnel data={data.business.funnel} />
              </CardContent>
            </Card>
          </div>

          {data.business.byIntent.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Calls by intent</CardTitle>
              </CardHeader>
              <CardContent>
                <BarSeries data={data.business.byIntent} color="hsl(var(--primary) / 0.85)" />
              </CardContent>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="quality" className="mt-0 space-y-4 pt-4">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {data.quality.kpis.map((kpi) => (
              <MetricCard key={kpi.id} {...kpi} />
            ))}
          </div>

          {data.quality.accuracyTrend.length === 0 &&
          data.quality.resolution.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center">
                <p className="text-[13px] font-medium text-foreground">
                  AI quality analytics aren&apos;t available yet
                </p>
                <p className="mt-1 text-[12px] text-muted-foreground">
                  Accuracy, resolution and latency tracking is coming to the backend.
                </p>
              </CardContent>
            </Card>
          ) : (
            <>
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Answer accuracy</CardTitle>
                  <p className="text-xs text-muted-foreground">Last 14 days · %</p>
                </CardHeader>
                <CardContent>
                  <TrendChart data={data.quality.accuracyTrend} />
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                <CardTitle>Response latency</CardTitle>
                <p className="text-xs text-muted-foreground">Last 14 days · seconds</p>
              </CardHeader>
              <CardContent>
                <TrendChart data={data.quality.latency} />
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Resolution</CardTitle>
              <p className="text-xs text-muted-foreground">Share of calls · %</p>
            </CardHeader>
            <CardContent>
              <div className="flex items-center gap-6">
                <div className="flex flex-1 flex-col gap-2">
                  {data.quality.resolution.map((r) => (
                    <div key={r.label} className="flex items-center gap-2">
                      <span className="w-28 text-[12px] text-muted-foreground">{r.label}</span>
                      <div className="h-5 flex-1 overflow-hidden rounded-md bg-secondary">
                        <div
                          className={cn(
                            "flex h-full items-center rounded-md px-1.5 text-[11px] font-medium text-white",
                            r.label === "Answered" && "bg-success",
                            r.label === "Needs follow-up" && "bg-warning",
                            r.label === "Failed" && "bg-destructive",
                          )}
                          style={{ width: `${r.value}%` }}
                        >
                          {r.value}%
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
            </>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
