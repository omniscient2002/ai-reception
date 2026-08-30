"use client";

import * as React from "react";
import {
  CalendarCheck,
  Check,
  ChevronDown,
  Pause,
  Play,
  Sparkles,
} from "lucide-react";

import { cn } from "@/lib/utils";
import type { Call } from "@/lib/types";
import { formatDuration, formatPhone, formatTime } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { CallStatusBadge } from "./call-status-badge";
import { AudioPlayer } from "./audio-player";
import { TranscriptView } from "./transcript-view";
import { TimelineView } from "./timeline-view";
import { usePlayback } from "./use-playback";
import { sentimentMeta } from "./status";

function LabelValue({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </div>
      <div className="mt-0.5 text-[13px] text-foreground">{value}</div>
    </div>
  );
}

function OverviewView({ call }: { call: Call }) {
  return (
    <div className="space-y-4 px-5 pb-6">
      <div className="rounded-xl border border-border bg-primary/[0.03] p-4">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-primary">
          <Sparkles className="size-3.5" />
          AI summary
        </div>
        <p className="mt-2 text-[14px] leading-relaxed text-foreground">
          {call.summary}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {call.outcomeLabel && (
            <Badge variant="success">
              <Check className="size-3" /> {call.outcomeLabel}
            </Badge>
          )}
          {call.sentiment && (
            <Badge variant="muted">{sentimentMeta[call.sentiment].label}</Badge>
          )}
          {call.leadQuality && (
            <Badge variant="secondary">Lead quality: {call.leadQuality}</Badge>
          )}
        </div>
      </div>

      {call.businessOutcome && (
        <div className="rounded-xl border border-border p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Call outcome
          </div>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3">
            <LabelValue label="Intent" value={call.businessOutcome.intent} />
            <LabelValue label="Customer" value={call.businessOutcome.customer} />
            <div className="col-span-2">
              <LabelValue label="Result" value={call.businessOutcome.result} />
            </div>
            {call.businessOutcome.revenueOpportunity && (
              <LabelValue
                label="Revenue opportunity"
                value={call.businessOutcome.revenueOpportunity}
              />
            )}
            {call.businessOutcome.nextAction && (
              <LabelValue label="Next action" value={call.businessOutcome.nextAction} />
            )}
          </dl>
        </div>
      )}
    </div>
  );
}

function ActionsView({ call }: { call: Call }) {
  const [openId, setOpenId] = React.useState<string | null>(call.actions[0]?.id ?? null);

  if (call.actions.length === 0) {
    return (
      <p className="px-5 py-12 text-center text-[13px] text-muted-foreground">
        No actions were taken on this call.
      </p>
    );
  }

  return (
    <div className="space-y-1.5 px-5 pb-6">
      {call.actions.map((action) => {
        const open = openId === action.id;
        return (
          <div
            key={action.id}
            className="overflow-hidden rounded-lg border border-border"
          >
            <button
              onClick={() => setOpenId(open ? null : action.id)}
              className="flex w-full items-center gap-2.5 px-3 py-2.5 text-left transition-colors hover:bg-secondary/50"
            >
              <span
                className={cn(
                  "flex size-5 items-center justify-center rounded-full",
                  action.status === "success"
                    ? "bg-success/10 text-success"
                    : action.status === "failed"
                      ? "bg-destructive/10 text-destructive"
                      : "bg-secondary text-muted-foreground",
                )}
              >
                <Check className="size-3" />
              </span>
              <span className="flex-1 text-[13px] font-medium text-foreground">
                {action.label}
              </span>
              <ChevronDown
                className={cn(
                  "size-4 text-muted-foreground transition-transform",
                  open && "rotate-180",
                )}
              />
            </button>
            {open && action.detail && (
              <div className="border-t border-border bg-secondary/30 px-3 py-2.5 pl-[42px] text-[12px] text-muted-foreground">
                {action.detail}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function CustomerView({ call }: { call: Call }) {
  const c = call.customer;
  if (!c) {
    return (
      <p className="px-5 py-12 text-center text-[13px] text-muted-foreground">
        No customer information for this call.
      </p>
    );
  }
  return (
    <div className="px-5 pb-6">
      <div className="flex items-center gap-3">
        <Avatar className="size-11">
          <AvatarFallback className="bg-primary/10 text-sm text-primary">
            {c.name.charAt(0)}
          </AvatarFallback>
        </Avatar>
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[15px] font-semibold text-foreground">{c.name}</span>
            {c.isNew && <Badge variant="secondary">New</Badge>}
          </div>
          <div className="text-[12px] text-muted-foreground">
            {formatPhone(c.phone)}
          </div>
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl border border-border p-4">
        <LabelValue label="Calls" value={c.calls} />
        <LabelValue label="Appointments" value={c.appointments} />
        <LabelValue label="Lifetime value" value={c.value} />
        <LabelValue
          label="Last contact"
          value={c.isNew ? "Today" : call.startedAt ? formatTime(call.startedAt) : "—"}
        />
      </dl>
    </div>
  );
}

export function CallDetailDrawer({
  call,
  open,
  onOpenChange,
}: {
  call: Call | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const playback = usePlayback(call?.durationSec ?? 0);
  const [tab, setTab] = React.useState("overview");

  if (!call) return null;

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full p-0 sm:max-w-[680px]">
        <SheetHeader className="border-b border-border px-5 pb-4">
          <div className="flex items-start gap-3 pr-8">
            <Avatar className="mt-0.5 size-10">
              <AvatarFallback className="bg-primary/10 text-primary">
                {call.callerName.charAt(0)}
              </AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <SheetTitle>{call.callerName}</SheetTitle>
                <CallStatusBadge status={call.status} />
              </div>
              <div className="mt-0.5 text-[13px] text-muted-foreground">
                {formatPhone(call.callerPhone)}
              </div>
              <div className="mt-1.5 flex items-center gap-2 text-[12px] text-muted-foreground">
                {call.outcomeLabel && (
                  <>
                    <span className="flex items-center gap-1 text-success">
                      <CalendarCheck className="size-3.5" />
                      {call.outcomeLabel}
                    </span>
                    <span className="text-muted-foreground/40">·</span>
                  </>
                )}
                <span className="tnum">{formatDuration(call.durationSec)}</span>
              </div>
            </div>
            <button
              onClick={playback.toggle}
              className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm transition-transform hover:scale-105 active:scale-95"
              aria-label={playback.playing ? "Pause recording" : "Play recording"}
            >
              {playback.playing ? (
                <Pause className="size-4" fill="currentColor" />
              ) : (
                <Play className="size-4 translate-x-px" fill="currentColor" />
              )}
            </button>
          </div>
        </SheetHeader>

        <Tabs
          value={tab}
          onValueChange={setTab}
          className="flex min-h-0 flex-1 flex-col"
        >
          <TabsList className="mx-5 mt-3 h-8 self-start">
            <TabsTrigger value="overview" className="h-6 px-2.5 text-[12px]">
              Overview
            </TabsTrigger>
            <TabsTrigger value="transcript" className="h-6 px-2.5 text-[12px]">
              Transcript
            </TabsTrigger>
            <TabsTrigger value="timeline" className="h-6 px-2.5 text-[12px]">
              Timeline
            </TabsTrigger>
            <TabsTrigger value="actions" className="h-6 px-2.5 text-[12px]">
              Actions
            </TabsTrigger>
            <TabsTrigger value="customer" className="h-6 px-2.5 text-[12px]">
              Customer
            </TabsTrigger>
          </TabsList>

          <div className="min-h-0 flex-1 overflow-y-auto pt-4">
            <TabsContent value="overview" className="mt-0">
              <OverviewView call={call} />
            </TabsContent>
            <TabsContent value="transcript" className="mt-0">
              <div className="px-5 pb-2">
                <AudioPlayer
                  playback={playback}
                  waveform={call.waveform}
                  onSeek={playback.seek}
                />
              </div>
              <Separator className="mb-3" />
              <TranscriptView
                call={call}
                currentMs={playback.currentMs}
                playing={playback.playing}
                onSeek={playback.seek}
              />
            </TabsContent>
            <TabsContent value="timeline" className="mt-0">
              <TimelineView call={call} />
            </TabsContent>
            <TabsContent value="actions" className="mt-0">
              <ActionsView call={call} />
            </TabsContent>
            <TabsContent value="customer" className="mt-0">
              <CustomerView call={call} />
            </TabsContent>
          </div>
        </Tabs>
      </SheetContent>
    </Sheet>
  );
}
