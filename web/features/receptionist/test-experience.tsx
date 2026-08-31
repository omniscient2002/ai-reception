"use client";

import * as React from "react";
import {
  AlertTriangle,
  Check,
  Loader2,
  Mic,
  RotateCcw,
  Sparkles,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealTestResultToTestResult } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { RealReceptionistVersion } from "@/lib/api/schemas";
import type { TestResult } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";

const scenarios = [
  { id: "booking", label: "Book appointment", description: "A caller books a new appointment" },
  { id: "pricing", label: "Ask pricing", description: "A caller asks about costs" },
  { id: "cancellation", label: "Cancel appointment", description: "A caller cancels" },
  { id: "reschedule", label: "Reschedule", description: "A caller moves an appointment" },
  { id: "transfer", label: "Human transfer", description: "A caller asks for a manager" },
  { id: "after_hours", label: "After hours", description: "A call outside business hours" },
  { id: "unknown", label: "Unknown question", description: "A question the receptionist may not know" },
  { id: "custom", label: "Custom input", description: "Write your own caller message" },
];

type Phase = "idle" | "running" | "result" | "error";

export function TestExperience({
  open,
  onOpenChange,
  versions,
  onCompleted,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  versions: RealReceptionistVersion[] | null;
  onCompleted?: () => void;
}) {
  const [phase, setPhase] = React.useState<Phase>("idle");
  const [scenarioId, setScenarioId] = React.useState("booking");
  const [versionId, setVersionId] = React.useState<string>("");
  const [customInput, setCustomInput] = React.useState("");
  const [result, setResult] = React.useState<TestResult | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const testableVersions = React.useMemo(
    () => (versions ?? []).filter((v) => v.status !== "ARCHIVED"),
    [versions],
  );

  const defaultVersionId = React.useMemo(() => {
    const draft = testableVersions.find((v) => v.status === "DRAFT");
    const live = testableVersions.find((v) => v.status === "PUBLISHED");
    return (draft ?? live ?? testableVersions[0])?.id ?? "";
  }, [testableVersions]);

  const effectiveVersionId = versionId || defaultVersionId;

  const reset = React.useCallback(() => {
    setPhase("idle");
    setResult(null);
    setError(null);
  }, []);

  const poll = React.useCallback(async (runId: string) => {
    const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));
    for (let i = 0; i < 80; i++) {
      const run = await realApi.getReceptionistTestRun(runId);
      if (run.status === "COMPLETED") {
        if (run.result) {
          setResult(mapRealTestResultToTestResult(run.result));
          setPhase("result");
          onCompleted?.();
        }
        return;
      }
      if (run.status === "FAILED") {
        setError(run.error_message || "Test execution failed");
        setPhase("error");
        onCompleted?.();
        return;
      }
      if (run.status === "CANCELLED") {
        setError("Test was cancelled");
        setPhase("error");
        return;
      }
      await delay(1500);
    }
    setError("Test timed out waiting for a result");
    setPhase("error");
  }, [onCompleted]);

  const start = async () => {
    setPhase("running");
    setResult(null);
    setError(null);

    if (!env.isLive) {
      const r = await api.runTest(scenarioId);
      setResult(r);
      setPhase("result");
      return;
    }

    try {
      const run = await realApi.createReceptionistTestRun({
        version_id: effectiveVersionId,
        scenario_id: scenarioId,
        input: scenarioId === "custom" ? customInput : undefined,
        idempotency_key: crypto.randomUUID(),
      });
      await poll(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the test");
      setPhase("error");
    }
  };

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
            {env.isLive && testableVersions.length > 0 && (
              <div className="mb-3">
                <label className="text-[12px] font-medium text-muted-foreground">
                  Version to test
                </label>
                <select
                  value={effectiveVersionId}
                  onChange={(e) => setVersionId(e.target.value)}
                  className="mt-1 h-9 w-full rounded-lg border border-input bg-card px-3 text-[13px] shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
                >
                  {testableVersions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.status === "DRAFT" ? "Draft" : "Live"} ·{" "}
                      {v.created_at ? new Date(v.created_at).toLocaleString("en-IN") : v.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2">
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

            {scenarioId === "custom" && (
              <Textarea
                value={customInput}
                onChange={(e) => setCustomInput(e.target.value)}
                placeholder='e.g. "I need an appointment tomorrow after 5."'
                className="mt-3"
              />
            )}

            <Button className="mt-4 w-full gap-2" size="lg" onClick={start} disabled={!effectiveVersionId && env.isLive}>
              <Mic className="size-4" /> Start test
            </Button>
          </div>
        )}

        {phase === "running" && (
          <div className="flex flex-col items-center justify-center px-5 py-16">
            <span className="flex size-14 items-center justify-center rounded-full bg-primary/10">
              <Loader2 className="size-6 animate-spin text-primary" />
            </span>
            <p className="mt-4 text-[13px] text-muted-foreground">
              {env.isLive ? "Test queued — the receptionist is running this scenario…" : "Running…"}
            </p>
          </div>
        )}

        {phase === "error" && (
          <div className="px-5 pb-5">
            <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-center">
              <AlertTriangle className="mx-auto size-6 text-destructive" />
              <p className="mt-2 text-[14px] font-medium text-foreground">Test failed</p>
              <p className="mt-1 text-[13px] text-muted-foreground">{error}</p>
            </div>
            <Button className="mt-4 w-full gap-1.5" variant="outline" onClick={reset}>
              <RotateCcw className="size-4" /> Try again
            </Button>
          </div>
        )}

        {phase === "result" && result && (
          <div className="px-5 pb-5">
            <div className="mt-2 space-y-4">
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
                    <Sparkles className="size-3.5" /> Result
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
                    <span className={c.passed ? "text-foreground" : "text-warning-foreground"}>{c.label}</span>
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

              {result.transcript.length > 0 && (
                <div className="max-h-48 space-y-2 overflow-y-auto rounded-lg border border-border p-3">
                  {result.transcript.map((t) => (
                    <div key={t.id} className={cn("text-[13px] leading-relaxed", t.speaker === "ai" ? "text-foreground" : "text-muted-foreground")}>
                      <span className={cn("mr-2 text-[11px] font-semibold uppercase", t.speaker === "ai" ? "text-primary" : "text-foreground/60")}>
                        {t.speaker === "ai" ? "Receptionist" : "Caller"}
                      </span>
                      {t.text}
                    </div>
                  ))}
                </div>
              )}

              <Button className="w-full gap-1.5" variant="outline" onClick={reset}>
                <RotateCcw className="size-4" /> Test again
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
