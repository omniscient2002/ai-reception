"use client";

import Link from "next/link";
import { AudioLines, Loader2, Mic } from "lucide-react";

import { cn } from "@/lib/utils";
import type { LiveCall } from "@/lib/types";
import { formatDurationShort } from "@/lib/format";
import { StatusDot } from "@/components/ui/status-dot";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const stateConfig = {
  ai_speaking: {
    icon: AudioLines,
    label: "AI speaking",
    iconClass: "text-primary animate-pulse-dot",
  },
  ai_listening: {
    icon: Mic,
    label: "AI listening",
    iconClass: "text-success animate-pulse-dot",
  },
  ai_processing: {
    icon: Loader2,
    label: "AI processing",
    iconClass: "text-muted-foreground animate-spin",
  },
} as const;

export function LiveNow({ calls }: { calls: LiveCall[] }) {
  return (
    <Card className="flex flex-col">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>Live now</CardTitle>
        <span className="flex items-center gap-1.5 text-[11px] font-medium text-success">
          <StatusDot tone="success" pulse />
          {calls.length} live
        </span>
      </CardHeader>
      <CardContent className="flex-1 space-y-1">
        {calls.length === 0 ? (
          <p className="py-8 text-center text-[13px] text-muted-foreground">
            No calls right now
          </p>
        ) : (
          calls.map((call) => {
            const state = stateConfig[call.status];
            const Icon = state.icon;
            return (
              <Link
                key={call.id}
                href="/calls"
                className="flex items-center gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-secondary/60"
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-secondary text-[12px] font-semibold text-secondary-foreground">
                  {call.callerName.charAt(0)}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-[13px] font-medium text-foreground">
                      {call.callerName}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 text-[12px] text-muted-foreground">
                    <Icon className={cn("size-3.5", state.iconClass)} />
                    <span>{call.intent}</span>
                  </div>
                </div>
                <span className="text-[12px] text-muted-foreground tnum">
                  {formatDurationShort(call.elapsedSec)}
                </span>
              </Link>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}
