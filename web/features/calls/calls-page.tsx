"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { PhoneIncoming, Search, SlidersHorizontal, X } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealCall, mapRealCallDetail } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { Call, CallStatus, Sentiment } from "@/lib/types";
import { formatDuration, formatPhone, formatRelative } from "@/lib/format";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { CallStatusBadge } from "./call-status-badge";
import { CallDetailDrawer } from "./call-detail-drawer";
import { sentimentMeta } from "./status";

const STATUS_TABS: { value: CallStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "completed", label: "Completed" },
  { value: "missed", label: "Missed" },
  { value: "transferred", label: "Transferred" },
  { value: "failed", label: "Failed" },
];

const INTENTS = [
  "Appointment booking",
  "Reschedule",
  "Cancellation",
  "Pricing question",
  "General question",
  "Lead capture",
  "Transfer request",
  "After-hours",
] as const;

function CallsSkeleton() {
  return (
    <div className="space-y-1.5">
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <Skeleton key={i} className="h-[68px] rounded-lg" />
      ))}
    </div>
  );
}

function CallRow({
  call,
  onOpen,
}: {
  call: Call;
  onOpen: (call: Call) => void;
}) {
  return (
    <button
      onClick={() => onOpen(call)}
      className="group flex w-full items-center gap-4 px-4 py-3 text-left transition-colors hover:bg-secondary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring/40"
    >
      <Avatar className="size-9">
        <AvatarFallback className="bg-secondary text-[12px] font-semibold text-secondary-foreground">
          {call.callerName
            .split(" ")
            .slice(0, 2)
            .map((n) => n[0])
            .join("")}
        </AvatarFallback>
      </Avatar>

      <div className="w-[180px] shrink-0">
        <div className="truncate text-[13px] font-medium text-foreground">
          {call.callerName}
        </div>
        <div className="text-[12px] text-muted-foreground">
          {formatPhone(call.callerPhone)}
        </div>
      </div>

      <div className="hidden w-[150px] shrink-0 md:block">
        <div className="truncate text-[13px] text-foreground/80">{call.intent}</div>
        {call.sentiment && (
          <div className="text-[12px] text-muted-foreground">
            {sentimentMeta[call.sentiment].label}
          </div>
        )}
      </div>

      <div className="ml-auto flex items-center gap-4">
        <CallStatusBadge status={call.status} />
        <span className="hidden w-16 text-right text-[12px] text-muted-foreground tnum sm:block">
          {formatDuration(call.durationSec)}
        </span>
        <span className="hidden w-24 text-right text-[12px] text-muted-foreground lg:block">
          {call.startedAt ? formatRelative(call.startedAt) : "—"}
        </span>
      </div>
    </button>
  );
}

export function CallsPage() {
  const searchParams = useSearchParams();
  const [raw, setRaw] = React.useState<Call[] | null>(null);
  const [query, setQuery] = React.useState("");
  const [debouncedQuery, setDebouncedQuery] = React.useState("");
  const [status, setStatus] = React.useState<CallStatus | "all">("all");
  const [intent, setIntent] = React.useState<string>("all");
  const [sentiment, setSentiment] = React.useState<Sentiment | "all">("all");
  const [selected, setSelected] = React.useState<Call | null>(null);

  React.useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(query), 200);
    return () => window.clearTimeout(t);
  }, [query]);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listCalls(500).then((r) => r.items.map(mapRealCall))
      : () => api.getCalls().then((p) => p.items);
    load().then((items) => {
      if (active) setRaw(items);
    });
    return () => {
      active = false;
    };
  }, []);

  const calls = React.useMemo(() => {
    if (!raw) return null;
    let items = raw;
    if (status !== "all") items = items.filter((c) => c.status === status);
    if (intent !== "all") items = items.filter((c) => c.intent === intent);
    if (sentiment !== "all") items = items.filter((c) => c.sentiment === sentiment);
    if (debouncedQuery) {
      const q = debouncedQuery.toLowerCase();
      items = items.filter(
        (c) =>
          c.callerName.toLowerCase().includes(q) ||
          c.callerPhone.toLowerCase().includes(q) ||
          c.intent.toLowerCase().includes(q),
      );
    }
    return items;
  }, [raw, status, intent, sentiment, debouncedQuery]);

  const loading = calls === null;

  React.useEffect(() => {
    const id = searchParams.get("call");
    if (id) {
      const load = env.isLive
        ? () => realApi.getCall(id).then(mapRealCallDetail)
        : () => api.getCall(id);
      load().then((c) => {
        if (c) setSelected(c);
      });
    }
  }, [searchParams]);

  const hasFilters =
    status !== "all" || intent !== "all" || sentiment !== "all" || debouncedQuery;

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Calls
          </h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            Every call your receptionist handled, with recordings and summaries.
          </p>
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search calls…"
            className="pl-8"
          />
        </div>

        <Select value={intent} onValueChange={setIntent} disabled={env.isLive}>
          <SelectTrigger className="w-[170px]">
            <SlidersHorizontal className="size-3.5 text-muted-foreground" />
            <SelectValue placeholder="Intent" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All intents</SelectItem>
            {INTENTS.map((i) => (
              <SelectItem key={i} value={i}>
                {i}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={sentiment}
          onValueChange={(v) => setSentiment(v as Sentiment | "all")}
          disabled={env.isLive}
        >
          <SelectTrigger className="w-[140px]">
            <SelectValue placeholder="Sentiment" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All sentiment</SelectItem>
            <SelectItem value="positive">Positive</SelectItem>
            <SelectItem value="neutral">Neutral</SelectItem>
            <SelectItem value="negative">Negative</SelectItem>
          </SelectContent>
        </Select>

        {hasFilters && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setStatus("all");
              setIntent("all");
              setSentiment("all");
              setQuery("");
            }}
            className="text-muted-foreground"
          >
            <X className="size-3.5" /> Clear
          </Button>
        )}
      </div>

      <div className="mt-4 flex items-center gap-1 border-b border-border">
        {STATUS_TABS.map((tab) => (
          <button
            key={tab.value}
            onClick={() => setStatus(tab.value)}
            className={cn(
              "relative px-3 py-2 text-[13px] font-medium transition-colors",
              status === tab.value
                ? "text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {tab.label}
            {status === tab.value && (
              <span className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-primary" />
            )}
          </button>
        ))}
      </div>

      <div className="mt-3 overflow-hidden rounded-xl border border-border bg-card shadow-card">
        {loading ? (
          <CallsSkeleton />
        ) : calls.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-6 py-20 text-center">
            <span className="flex size-11 items-center justify-center rounded-full bg-secondary">
              <PhoneIncoming className="size-5 text-muted-foreground" />
            </span>
            <h3 className="mt-3 text-[15px] font-semibold text-foreground">
              No calls found
            </h3>
            <p className="mt-1 max-w-sm text-[13px] text-muted-foreground">
              {hasFilters
                ? "No calls match your current filters. Try adjusting or clearing them."
                : "Once your receptionist handles a call, you'll see recordings, summaries, transcripts and outcomes here."}
            </p>
            {hasFilters && (
              <Button
                variant="outline"
                size="sm"
                className="mt-4"
                onClick={() => {
                  setStatus("all");
                  setIntent("all");
                  setSentiment("all");
                  setQuery("");
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        ) : (
          <div className="divide-y divide-border">
            {calls.map((call) => (
              <CallRow key={call.id} call={call} onOpen={setSelected} />
            ))}
          </div>
        )}
      </div>

      <CallDetailDrawer
        key={selected?.id ?? "empty"}
        call={selected}
        open={!!selected}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
      />
    </div>
  );
}
