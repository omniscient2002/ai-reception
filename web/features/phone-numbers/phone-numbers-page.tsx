"use client";

import * as React from "react";
import { toast } from "sonner";
import { Plus } from "lucide-react";

import { api, realApi } from "@/lib/api/client";
import { mapRealPhoneNumber } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { PhoneNumber } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";

const statusMeta: Record<PhoneNumber["status"], { label: string; badge: "success" | "warning" | "destructive"; tone: "success" | "warning" | "error" }> = {
  active: { label: "Active", badge: "success", tone: "success" },
  pending: { label: "Pending", badge: "warning", tone: "warning" },
  failed: { label: "Failed", badge: "destructive", tone: "error" },
};

export function PhoneNumbersPage() {
  const [numbers, setNumbers] = React.useState<PhoneNumber[] | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listPhoneNumbers().then((r) => r.items.map(mapRealPhoneNumber))
      : () => api.getPhoneNumbers();
    load().then((n) => {
      if (active) setNumbers(n);
    });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Phone numbers
          </h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            The numbers your customers call to reach your receptionist.
          </p>
        </div>
        <Button className="gap-1.5" onClick={() => toast.success("Number provisioning started")}>
          <Plus className="size-4" /> Add number
        </Button>
      </div>

      <div className="mt-5 overflow-hidden rounded-xl border border-border bg-card shadow-card">
        {!numbers ? (
          <div className="space-y-1.5 p-3">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-[60px] rounded-lg" />
            ))}
          </div>
        ) : (
          <div className="divide-y divide-border">
            {numbers.map((n) => {
              const meta = statusMeta[n.status];
              return (
                <div key={n.id} className="flex items-center gap-4 px-4 py-3">
                  <span className="text-[15px] font-semibold tracking-tight text-foreground tnum">
                    {n.number}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[13px] text-muted-foreground">
                    {n.business}
                  </span>
                  <Badge variant="outline" className="text-[12px]">
                    {n.source}
                  </Badge>
                  <span className="flex items-center gap-1.5 text-[13px]">
                    <StatusDot tone={meta.tone} pulse={n.status === "pending"} />
                    <Badge variant={meta.badge}>{meta.label}</Badge>
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
