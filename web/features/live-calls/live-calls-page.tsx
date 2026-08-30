"use client";

import * as React from "react";
import {
  AudioLines,
  Loader2,
  Mic,
  PhoneForwarded,
  Radio,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { api } from "@/lib/api/client";
import { mapRealLiveCall } from "@/lib/api/mappers";
import { RealLiveSnapshotSchema } from "@/lib/api/schemas";
import { env } from "@/lib/env";
import type { LiveCallDetail } from "@/lib/types";
import { formatDurationShort, formatPhone } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusDot } from "@/components/ui/status-dot";
import { sentimentMeta } from "@/features/calls/status";

const stateConfig = {
  ai_speaking: { icon: AudioLines, label: "AI speaking", cls: "text-primary animate-pulse-dot" },
  ai_listening: { icon: Mic, label: "AI listening", cls: "text-success animate-pulse-dot" },
  ai_processing: { icon: Loader2, label: "AI processing", cls: "text-muted-foreground animate-spin" },
} as const;

type ConnectionState = "connecting" | "open" | "reconnecting";

function useNow(intervalMs = 1000) {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(t);
  }, [intervalMs]);
  return now;
}

export function LiveCallsPage() {
  const [snapshot, setSnapshot] = React.useState<{
    items: LiveCallDetail[];
    at: number;
  } | null>(null);
  const [connection, setConnection] = React.useState<ConnectionState>("connecting");
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const now = useNow(1000);

  React.useEffect(() => {
    let active = true;

    if (!env.isLive) {
      api.getLiveCallDetails().then((items) => {
        if (active) {
          setSnapshot({ items, at: Date.now() });
          setSelectedId((prev) => prev ?? items[0]?.id ?? null);
          setConnection("open");
        }
      });
      return () => {
        active = false;
      };
    }

    const es = new EventSource("/api/bff/v1/admin/live/stream");
    es.onopen = () => setConnection("open");
    es.onerror = () => setConnection("reconnecting");
    es.onmessage = (event) => {
      let data: unknown;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }
      const parsed = RealLiveSnapshotSchema.safeParse(data);
      if (!parsed.success) return;
      const items = parsed.data.items.map(mapRealLiveCall);
      setSnapshot({ items, at: Date.now() });
      setSelectedId((prev) => prev ?? items[0]?.id ?? null);
    };
    return () => {
      active = false;
      es.close();
    };
  }, []);

  const calls = snapshot?.items ?? null;
  const selected = calls?.find((c) => c.id === selectedId) ?? null;

  const elapsed = React.useCallback(
    (c: LiveCallDetail) => {
      if (c.startedAt) {
        return Math.max(0, Math.floor((now - new Date(c.startedAt).getTime()) / 1000));
      }
      return c.elapsedSec + Math.max(0, Math.floor((now - (snapshot?.at ?? now)) / 1000));
    },
    [now, snapshot?.at],
  );

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] min-h-0">
      <aside className="flex w-[320px] shrink-0 flex-col border-r border-border bg-card/60">
        <div className="border-b border-border px-4 py-3">
          <div className="flex items-center gap-2">
            <h1 className="text-[15px] font-semibold text-foreground">Live calls</h1>
            <span
              className={cn(
                "flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium",
                connection === "open"
                  ? "bg-success/10 text-success"
                  : "bg-warning/15 text-warning-foreground",
              )}
            >
              <StatusDot tone={connection === "open" ? "success" : "warning"} pulse />
              {connection === "open"
                ? `${calls?.length ?? 0} now`
                : connection === "reconnecting"
                  ? "Reconnecting"
                  : "Connecting"}
            </span>
          </div>
        </div>
        <div className="flex-1 space-y-1 overflow-y-auto p-2">
          {!calls
            ? [0, 1, 2].map((i) => (
                <div key={i} className="skeleton h-[76px] rounded-lg" />
              ))
            : calls.map((c) => {
                const state = stateConfig[c.status];
                const active = c.id === selectedId;
                return (
                  <button
                    key={c.id}
                    onClick={() => setSelectedId(c.id)}
                    className={cn(
                      "w-full rounded-lg border p-3 text-left transition-colors",
                      active
                        ? "border-primary/30 bg-primary/5"
                        : "border-transparent hover:bg-secondary/50",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <StatusDot tone="success" pulse />
                      <span className="truncate text-[13px] font-medium text-foreground">
                        {c.callerName}
                      </span>
                      <span className="ml-auto text-[12px] text-muted-foreground tnum">
                        {formatDurationShort(elapsed(c))}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-1.5 text-[12px] text-muted-foreground">
                      <state.icon className={cn("size-3.5", state.cls)} />
                      {c.intent}
                    </div>
                  </button>
                );
              })}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        {selected ? (
          <>
            <div className="flex items-center gap-3 border-b border-border px-5 py-3">
              <span className="flex size-9 items-center justify-center rounded-full bg-destructive/10">
                <Radio className="size-4 text-destructive" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-[14px] font-semibold text-foreground">
                    {selected.callerName}
                  </span>
                  <Badge variant="destructive" className="gap-1">
                    <StatusDot tone="error" pulse /> Live
                  </Badge>
                </div>
                <div className="text-[12px] text-muted-foreground">
                  {formatPhone(selected.phone)} · {selected.intent} ·{" "}
                  {sentimentMeta[selected.sentiment].label}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" className="h-8">
                  Listen
                </Button>
                <Button size="sm" className="h-8 gap-1.5">
                  <PhoneForwarded className="size-3.5" /> Transfer
                </Button>
              </div>
            </div>

            <div className="grid flex-1 grid-cols-1 gap-4 overflow-y-auto p-5 lg:grid-cols-3">
              <div className="space-y-3 lg:col-span-2">
                {selected.transcript.length === 0 ? (
                  <div className="flex h-full min-h-[200px] items-center justify-center rounded-xl border border-dashed border-border text-[13px] text-muted-foreground">
                    Live transcript isn&apos;t available yet — realtime streaming is on the way.
                  </div>
                ) : (
                  selected.transcript.map((t, i) => {
                    const isLast = i === selected.transcript.length - 1;
                    const isAi = t.speaker === "ai";
                    return (
                      <div key={t.id} className={cn("flex", isAi ? "justify-start" : "justify-end")}>
                        <div
                          className={cn(
                            "max-w-[80%] rounded-xl px-3 py-2 text-[13px]",
                            isAi
                              ? "rounded-tl-sm border border-border bg-card text-foreground shadow-card"
                              : "rounded-tr-sm bg-primary/10 text-foreground",
                          )}
                        >
                          <div
                            className={cn(
                              "mb-0.5 text-[10px] font-semibold uppercase tracking-wide",
                              isAi ? "text-primary" : "text-foreground/60",
                            )}
                          >
                            {isAi ? "Receptionist" : selected.callerName.split(" ")[0]}
                          </div>
                          <p className="leading-relaxed">{t.text}</p>
                          {isLast && (
                            <div className="mt-1 flex items-center gap-1 text-[10px] text-muted-foreground">
                              <StatusDot tone={isAi ? "success" : "info"} pulse />
                              {isAi ? "Speaking" : "Listening"}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              <div className="space-y-2">
                <h3 className="text-[12px] font-semibold uppercase tracking-wide text-muted-foreground">
                  Actions
                </h3>
                {selected.actions.length === 0 ? (
                  <p className="text-[12px] text-muted-foreground">
                    No actions recorded yet for this call.
                  </p>
                ) : (
                  selected.actions.map((a) => (
                    <div
                      key={a.id}
                      className="flex items-center gap-2 rounded-lg border border-border px-3 py-2"
                    >
                      <StatusDot tone={a.status === "success" ? "success" : "info"} />
                      <div className="min-w-0 flex-1">
                        <div className="text-[13px] font-medium text-foreground">{a.label}</div>
                        {a.detail && (
                          <div className="text-[12px] text-muted-foreground">{a.detail}</div>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="flex flex-1 items-center justify-center text-[13px] text-muted-foreground">
            No live calls right now
          </div>
        )}
      </section>
    </div>
  );
}
