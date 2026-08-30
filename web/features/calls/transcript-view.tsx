"use client";

import * as React from "react";

import { cn } from "@/lib/utils";
import type { Call } from "@/lib/types";
import { formatTime } from "@/lib/format";

export function TranscriptView({
  call,
  currentMs,
  playing,
  onSeek,
}: {
  call: Call;
  currentMs: number;
  playing: boolean;
  onSeek: (ms: number) => void;
}) {
  const activeIndex = call.transcript.findIndex(
    (s) => currentMs >= s.startMs && currentMs < s.endMs,
  );
  const activeRef = React.useRef<HTMLDivElement | null>(null);

  React.useEffect(() => {
    if (playing && activeRef.current) {
      activeRef.current.scrollIntoView({
        block: "center",
        behavior: "smooth",
      });
    }
  }, [activeIndex, playing]);

  if (call.transcript.length === 0) {
    return (
      <p className="py-12 text-center text-[13px] text-muted-foreground">
        No transcript available for this call.
      </p>
    );
  }

  const callStartMs = call.startedAt ? new Date(call.startedAt).getTime() : 0;

  return (
    <div className="space-y-4 px-5 pb-6">
      {call.transcript.map((seg, i) => {
        const active = i === activeIndex;
        const isAi = seg.speaker === "ai";
        return (
          <div
            key={seg.id}
            ref={active ? activeRef : undefined}
            onClick={() => onSeek(seg.startMs)}
            className={cn(
              "group flex cursor-pointer gap-3 rounded-lg px-2 py-1.5 transition-colors",
              active ? "bg-primary/[0.05]" : "hover:bg-secondary/50",
            )}
          >
            <span
              className={cn(
                "mt-0.5 w-11 shrink-0 text-right text-[11px] leading-5 tnum",
                active ? "text-primary" : "text-muted-foreground/60",
              )}
            >
              {formatTime(new Date(callStartMs + seg.startMs).toISOString())}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span
                  className={cn(
                    "text-[11px] font-semibold uppercase tracking-wide",
                    isAi ? "text-primary" : "text-foreground/70",
                  )}
                >
                  {isAi ? "Receptionist" : call.callerName.split(" ")[0]}
                </span>
              </div>
              <p
                className={cn(
                  "text-[14px] leading-relaxed",
                  active ? "text-foreground" : "text-foreground/85",
                )}
              >
                {seg.text}
              </p>
            </div>
          </div>
        );
      })}
    </div>
  );
}
