"use client";

import * as React from "react";
import { Download } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealBilling } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { BillingData } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

function UsageBar({ used, included, label }: { used: number; included: number; label: string }) {
  const pct = included > 0 ? Math.min(100, Math.round((used / included) * 100)) : 0;
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-[12px]">
        <span className="font-medium text-foreground">{label}</span>
        <span className="text-muted-foreground tnum">
          {used.toLocaleString("en-IN")} {included > 0 ? `/ ${included.toLocaleString("en-IN")}` : ""}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-secondary">
        <div
          className={cn(
            "h-full rounded-full",
            pct > 90 ? "bg-warning" : "bg-primary",
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function BillingPage() {
  const [data, setData] = React.useState<BillingData | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.getBilling().then(mapRealBilling)
      : () => api.getBilling();
    load().then((b) => {
      if (active) setData(b);
    });
    return () => {
      active = false;
    };
  }, []);

  if (!data) {
    return (
      <div className="mx-auto max-w-[1200px] space-y-4 p-6">
        <Skeleton className="h-9 w-44" />
        <Skeleton className="h-[120px] rounded-xl" />
        <Skeleton className="h-[200px] rounded-xl" />
      </div>
    );
  }

  const invoiceMeta: Record<BillingData["invoices"][number]["status"], "success" | "muted" | "destructive"> = {
    paid: "success",
    open: "muted",
    overdue: "destructive",
  };

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Billing</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">
          Your plan, usage and invoices.
        </p>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle>Plan</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex items-baseline gap-1">
              <span className="text-3xl font-semibold tracking-tight text-foreground">
                {data.price}
              </span>
              <span className="text-[13px] text-muted-foreground">{data.billingCycle}</span>
            </div>
            <Badge variant="secondary" className="mt-2">
              {data.plan} plan
            </Badge>
            <Button variant="outline" size="sm" className="mt-4 w-full">
              Manage plan
            </Button>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Usage this month</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <UsageBar used={data.minutesUsed} included={data.minutesIncluded} label="Call minutes" />
            <UsageBar used={data.messagesUsed} included={data.messagesIncluded} label="Messages" />
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle>Invoices</CardTitle>
          <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground">
            <Download className="size-3.5" /> Download all
          </Button>
        </CardHeader>
        <CardContent>
          <div className="divide-y divide-border">
            {data.invoices.map((inv) => (
              <div key={inv.id} className="flex items-center gap-4 py-2.5">
                <span className="text-[13px] text-muted-foreground">{inv.date}</span>
                <span className="text-[13px] font-medium text-foreground">{inv.id.toUpperCase()}</span>
                <span className="ml-auto text-[13px] font-semibold text-foreground">
                  {inv.amount}
                </span>
                <Badge variant={invoiceMeta[inv.status]}>{inv.status}</Badge>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
