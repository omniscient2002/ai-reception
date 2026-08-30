"use client";

import * as React from "react";
import { toast } from "sonner";
import {
  AlertTriangle,
  Check,
  Mic,
  PhoneOff,
  RotateCcw,
  Sparkles,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { api } from "@/lib/api/client";
import type { TestResult, TranscriptSegment } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { StatusDot } from "@/components/ui/status-dot";

const scenarios = [
  { id: "book", label: "Book appointment", description: "A caller books a new appointment" },
  { id: "pricing", label: "Ask pricing", description: "A caller asks about costs" },
  { id: "reschedule", label: "Reschedule", description: "A caller moves an appointment" },
  { id: "cancel", label: "Cancel appointment", description: "A caller cancels" },
  { id: "angry", label: "Angry customer", description: "A frustrated caller" },
  { id: "after-hours", label: "After-hours", description: "A call outside business hours" },
  { id: "lead", label: "New lead", description: "A first-time enquiry" },
  { id: "custom", label: "Custom", description: "Write your own scenario" },
];

type Phase = "idle" | "connecting" | "live" | "result";

export function TestExperience({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const [phase, setPhase] = React.useState<Phase>("idle");
  const [scenarioId, setScenarioId] = React.useState("book");
  const [result, setResult] = React.useState<TestResult | null>(null);
  const [lines, setLines] = React.useState<TranscriptSegment[]>([]);
  const scrollRef = React.useRef<HTMLDivElement>(null);

  const reset = React.useCallback(() => {
    setPhase("idle");
    setResult(null);
    setLines([]);
  }, []);

  React.useEffect(() => {
    if (phase !== "live" || !result) return;
    let i = 0;
    const all = result.transcript;
    const interval = window.setInterval(() => {
      i += 1;
      setLines(all.slice(0, i));
      if (i >= all.length) {
        window.clearInterval(interval);
        window.setTimeout(() => setPhase("result"), 400);
      }
    }, 1100);
    return () => window.clearInterval(interval);
  }, [phase, result]);

  React.useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [lines]);

  const start = async () => {
    setLines([]);
    setPhase("connecting");
    const r = await api.runTest(scenarioId);
    setResult(r);
    setPhase("live");
  };

  const lastLine = lines[lines.length - 1];
  const aiSpeaking = lastLine?.speaker === "ai";

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) reset();
      }}
    >
      <DialogContent className="max-w-xl p-0">
        <DialogHeader className="border-b border-border px-5 py-4">
          <DialogTitle className="text-base">Test your receptionist</DialogTitle>
        </DialogHeader>

        {phase === "idle" && (
          <div className="px-5 pb-5">
            <p className="text-[13px] text-muted-foreground">
              Pick a scenario to see how your receptionist handles it.
            </p>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {scenarios.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setScenarioId(s.id)}
                  className={cn(
                    "rounded-lg border p-3 text-left transition-colors",
                    scenarioId === s.id
                      ? "border-primary/40 bg-primary/5"
                      : "border-border hover:border-input",
                  )}
                >
                  <div className="text-[13px] font-medium text-foreground">{s.label}</div>
                  <div className="mt-0.5 text-[12px] text-muted-foreground">{s.description}</div>
                </button>
              ))}
            </div>
            <Button className="mt-4 w-full gap-2" size="lg" onClick={start}>
              <Mic className="size-4" /> Start test
            </Button>
          </div>
        )}

        {phase === "connecting" && (
          <div className="flex flex-col items-center justify-center px-5 py-16">
            <span className="flex size-14 items-center justify-center rounded-full bg-primary/10">
              <span className="size-3 animate-pulse-dot rounded-full bg-primary" />
            </span>
            <p className="mt-4 text-[13px] text-muted-foreground">Connecting to your receptionist…</p>
          </div>
        )}

        {(phase === "live" || phase === "result") && result && (
          <div className="px-5 pb-5">
            {phase === "live" && (
              <div className="mb-3 flex items-center justify-between rounded-lg bg-secondary/50 px-3 py-2">
                <span className="flex items-center gap-2 text-[12px] font-medium text-foreground">
                  <StatusDot tone={aiSpeaking ? "success" : "info"} pulse />
                  {aiSpeaking ? "Receptionist speaking" : "Caller speaking"}
                </span>
                <button
                  onClick={() => setPhase("result")}
                  className="flex items-center gap-1.5 rounded-md px-2 py-1 text-[12px] font-medium text-destructive hover:bg-destructive/10"
                >
                  <PhoneOff className="size-3.5" /> End test
                </button>
              </div>
            )}

            <div
              ref={scrollRef}
              className="max-h-64 space-y-3 overflow-y-auto rounded-lg border border-border p-3"
            >
              {lines.map((l, i) => (
                <div key={i} className={cn("text-[13px] leading-relaxed", l.speaker === "ai" ? "text-foreground" : "text-muted-foreground")}>
                  <span className={cn("mr-2 text-[11px] font-semibold uppercase", l.speaker === "ai" ? "text-primary" : "text-foreground/60")}>
                    {l.speaker === "ai" ? "Asha" : "Caller"}
                  </span>
                  {l.text}
                </div>
              ))}
            </div>

            {phase === "result" && (
              <div className="mt-4 space-y-4">
                <div className="flex items-center gap-4 rounded-xl border border-border p-4">
                  <div className="relative flex size-16 items-center justify-center">
                    <svg viewBox="0 0 36 36" className="size-16 -rotate-90">
                      <circle cx="18" cy="18" r="15.5" fill="none" stroke="hsl(var(--border))" strokeWidth="3" />
                      <circle
                        cx="18"
                        cy="18"
                        r="15.5"
                        fill="none"
                        stroke={result.score >= 90 ? "hsl(var(--success))" : "hsl(var(--warning))"}
                        strokeWidth="3"
                        strokeLinecap="round"
                        strokeDasharray={`${(result.score / 100) * 97.4} 97.4`}
                      />
                    </svg>
                    <span className="absolute text-[16px] font-bold text-foreground">{result.score}</span>
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-primary">
                      <Sparkles className="size-3.5" /> AI reasoning
                    </div>
                    <p className="mt-1 text-[13px] leading-relaxed text-foreground">{result.summary}</p>
                  </div>
                </div>

                <div className="space-y-1">
                  {result.checks.map((c) => (
                    <div key={c.label} className="flex items-center gap-2 text-[13px]">
                      <span
                        className={cn(
                          "flex size-5 items-center justify-center rounded-full",
                          c.passed ? "bg-success/10 text-success" : "bg-warning/15 text-warning-foreground",
                        )}
                      >
                        {c.passed ? <Check className="size-3" /> : <AlertTriangle className="size-3" />}
                      </span>
                      <span className={c.passed ? "text-foreground" : "text-warning-foreground"}>
                        {c.label}
                      </span>
                    </div>
                  ))}
                </div>

                {result.issues.length > 0 && (
                  <div className="rounded-xl border border-warning/30 bg-warning/5 p-3.5">
                    <div className="flex items-center gap-1.5 text-[12px] font-semibold text-warning-foreground">
                      <AlertTriangle className="size-3.5" /> Issues found
                    </div>
                    {result.issues.map((issue) => (
                      <div key={issue.title} className="mt-2">
                        <div className="text-[13px] font-medium text-foreground">{issue.title}</div>
                        <div className="text-[12px] text-muted-foreground">{issue.detail}</div>
                      </div>
                    ))}
                  </div>
                )}

                <div className="flex gap-2">
                  <Button
                    className="flex-1"
                    onClick={() => {
                      onOpenChange(false);
                      toast.success("Receptionist updated");
                    }}
                  >
                    Fix receptionist
                  </Button>
                  <Button variant="outline" className="gap-1.5" onClick={reset}>
                    <RotateCcw className="size-4" /> Test again
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
