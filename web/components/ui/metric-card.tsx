"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";

import { cn } from "@/lib/utils";
import { Card } from "@/components/ui/card";

export function MetricCard({
  label,
  value,
  delta,
  deltaLabel,
  positiveIsGood = true,
  hint,
}: {
  label: string;
  value: string;
  delta?: number;
  deltaLabel?: string;
  positiveIsGood?: boolean;
  hint?: string;
}) {
  const hasDelta = delta !== undefined;
  const isUp = hasDelta && delta! >= 0;
  const isGood = isUp === positiveIsGood;

  return (
    <Card className="group p-4 transition-all duration-150 hover:shadow-card-hover">
      <div className="flex items-center justify-between">
        <span className="text-[13px] font-medium text-muted-foreground">
          {label}
        </span>
        {hint && (
          <span className="text-[11px] text-muted-foreground/70">{hint}</span>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-[26px] font-semibold leading-none tracking-tight tnum">
          {value}
        </span>
        {hasDelta && (
          <span
            className={cn(
              "inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[12px] font-medium tnum",
              isGood
                ? "bg-success/10 text-success"
                : "bg-destructive/10 text-destructive",
            )}
          >
            {isUp ? (
              <ArrowUpRight className="size-3.5" />
            ) : (
              <ArrowDownRight className="size-3.5" />
            )}
            {deltaLabel?.startsWith("%") ? deltaLabel : `${Math.abs(delta!)}%`}
          </span>
        )}
      </div>
      {deltaLabel && (
        <div className="mt-1 text-[11px] text-muted-foreground/80">
          {deltaLabel}
        </div>
      )}
    </Card>
  );
}
