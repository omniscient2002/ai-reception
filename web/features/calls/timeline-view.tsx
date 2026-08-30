"use client";

import {
  CalendarCheck,
  CalendarSearch,
  CheckCircle2,
  MessageSquare,
  PhoneForwarded,
  PhoneIncoming,
  Send,
  StickyNote,
  Target,
  UserPlus,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import type { Call, CallEventType } from "@/lib/types";
import { formatTime } from "@/lib/format";

const eventIcon: Record<CallEventType, LucideIcon> = {
  call_started: PhoneIncoming,
  intent_detected: Target,
  calendar_searched: CalendarSearch,
  appointment_booked: CalendarCheck,
  confirmation_sent: Send,
  call_completed: CheckCircle2,
  customer_created: UserPlus,
  sms_sent: MessageSquare,
  transferred: PhoneForwarded,
  message_taken: StickyNote,
};

const eventTone: Record<CallEventType, string> = {
  call_started: "text-muted-foreground bg-secondary",
  intent_detected: "text-primary bg-primary/10",
  calendar_searched: "text-primary bg-primary/10",
  appointment_booked: "text-success bg-success/10",
  confirmation_sent: "text-success bg-success/10",
  call_completed: "text-success bg-success/10",
  customer_created: "text-primary bg-primary/10",
  sms_sent: "text-primary bg-primary/10",
  transferred: "text-warning-foreground bg-warning/15",
  message_taken: "text-muted-foreground bg-secondary",
};

export function TimelineView({ call }: { call: Call }) {
  return (
    <ol className="px-5 pb-6">
      {call.events.map((event, i) => {
        const Icon = eventIcon[event.type] ?? CheckCircle2;
        const tone = eventTone[event.type] ?? "text-muted-foreground bg-secondary";
        const isLast = i === call.events.length - 1;
        return (
          <li key={event.id} className="relative flex gap-3 pb-5 last:pb-0">
            {!isLast && (
              <span className="absolute left-[15px] top-8 h-full w-px bg-border" />
            )}
            <span
              className={cn(
                "z-10 flex size-8 shrink-0 items-center justify-center rounded-full border border-border bg-card",
                tone,
              )}
            >
              <Icon className="size-4" />
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-[13px] font-medium text-foreground">
                  {event.label}
                </span>
                <span className="shrink-0 text-[11px] text-muted-foreground tnum">
                  {formatTime(event.at)}
                </span>
              </div>
              {event.detail && (
                <p className="mt-0.5 text-[12px] text-muted-foreground">
                  {event.detail}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
