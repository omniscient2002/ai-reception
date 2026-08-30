"use client";

import { Badge } from "@/components/ui/badge";
import { StatusDot } from "@/components/ui/status-dot";
import { statusMeta, type CallStatus } from "./status";

export function CallStatusBadge({ status }: { status: CallStatus }) {
  const meta = statusMeta[status];
  return (
    <Badge variant={meta.badge}>
      <StatusDot tone={meta.tone} pulse={meta.pulse} />
      {meta.label}
    </Badge>
  );
}
