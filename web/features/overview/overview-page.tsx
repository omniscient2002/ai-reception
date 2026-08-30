"use client";

import * as React from "react";
import { CheckCircle2, ChevronRight } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealOverview } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import { getGreeting } from "@/lib/format";
import type { OverviewData } from "@/lib/types";
import { useReceptionist } from "@/components/layout/receptionist-status";
import { StatusDot } from "@/components/ui/status-dot";
import { MetricCard } from "@/components/ui/metric-card";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CallActivityChart } from "./call-activity-chart";
import { NeedsAttention } from "./needs-attention";
import { LiveNow } from "./live-now";

function OverviewSkeleton() {
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Skeleton className="h-8 w-52" />
        <Skeleton className="h-4 w-72" />
      </div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-[100px] rounded-xl" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Skeleton className="h-[320px] rounded-xl xl:col-span-2" />
        <Skeleton className="h-[320px] rounded-xl" />
      </div>
    </div>
  );
}

const statusMeta = {
  live: { label: "Receptionist is live", tone: "success" as const },
  paused: { label: "Receptionist is paused", tone: "warning" as const },
  attention: { label: "Needs attention", tone: "warning" as const },
  offline: { label: "Receptionist is offline", tone: "neutral" as const },
};

export function OverviewPage() {
  const [data, setData] = React.useState<OverviewData | null>(null);
  const { status } = useReceptionist();
  const meta = statusMeta[status];

  React.useEffect(() => {
    let mounted = true;
    const load = env.isLive
      ? () => realApi.getOverview().then(mapRealOverview)
      : () => api.getOverview();
    load().then((d) => {
      if (mounted) setData(d);
    });
    return () => {
      mounted = false;
    };
  }, []);

  if (!data) return <OverviewSkeleton />;

  return (
    <div className="mx-auto max-w-[1200px] space-y-4 p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            {getGreeting()}
          </h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            Your receptionist handled{" "}
            <span className="font-medium text-foreground tnum">
              {data.callsToday} calls
            </span>{" "}
            today.
          </p>
        </div>
        <span className="flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-[13px] font-medium text-foreground shadow-card">
          <StatusDot tone={meta.tone} pulse={status === "live"} />
          {meta.label}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {data.kpis.map((kpi) => (
          <MetricCard
            key={kpi.id}
            label={kpi.label}
            value={kpi.value}
            delta={kpi.delta}
            deltaLabel={kpi.deltaLabel}
            positiveIsGood={kpi.positiveIsGood}
          />
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <CallActivityChart today={data.activity} />
        </div>
        <LiveNow calls={data.liveCalls} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>What your receptionist did</CardTitle>
            <p className="text-xs text-muted-foreground">Today, so far</p>
          </CardHeader>
          <CardContent className="space-y-1">
            {data.accomplishments.map((acc) => (
              <button
                key={acc.id}
                className="group flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left transition-colors hover:bg-secondary/60"
              >
                <CheckCircle2
                  className={cn(
                    "size-4",
                    acc.tone === "success" ? "text-success" : "text-muted-foreground",
                  )}
                />
                <span className="text-[13px] text-foreground">
                  <span className="font-semibold tnum">{acc.count}</span>{" "}
                  {acc.label}
                </span>
                <ChevronRight className="ml-auto size-4 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
              </button>
            ))}
          </CardContent>
        </Card>

        <NeedsAttention items={data.attention} />
      </div>
    </div>
  );
}
