"use client";

import * as React from "react";
import { toast } from "sonner";
import {
  FileText,
  Globe,
  HelpCircle,
  Link2,
  HardDrive,
  PenLine,
  Plus,
  type LucideIcon,
} from "lucide-react";

import { api } from "@/lib/api/client";
import { env } from "@/lib/env";
import { LiveUnavailable } from "@/components/live-unavailable";
import type { KnowledgeSource, KnowledgeType, UnansweredQuestion } from "@/lib/types";
import { formatRelative } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";

const typeIcon: Record<KnowledgeType, LucideIcon> = {
  website: Globe,
  pdf: FileText,
  faq: HelpCircle,
  text: FileText,
  url: Link2,
  drive: HardDrive,
  manual: PenLine,
};

const typeLabel: Record<KnowledgeType, string> = {
  website: "Website",
  pdf: "PDF",
  faq: "FAQ",
  text: "Text",
  url: "URL",
  drive: "Google Drive",
  manual: "Manual",
};

function statusMeta(status: KnowledgeSource["status"]) {
  if (status === "synced") return { label: "Synced", tone: "success" as const, pulse: false };
  if (status === "syncing") return { label: "Syncing", tone: "info" as const, pulse: true };
  return { label: "Error", tone: "error" as const, pulse: false };
}

export function KnowledgePage() {
  const [sources, setSources] = React.useState<KnowledgeSource[] | null>(null);
  const [questions, setQuestions] = React.useState<UnansweredQuestion[] | null>(null);

  React.useEffect(() => {
    let active = true;
    api.getKnowledgeSources().then((s) => {
      if (active) setSources(s);
    });
    api.getUnansweredQuestions().then((q) => {
      if (active) setQuestions(q);
    });
    return () => {
      active = false;
    };
  }, []);

  if (env.isLive) return <LiveUnavailable title="Knowledge" />;

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Knowledge</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            Your receptionist uses these sources to answer customer questions.
          </p>
        </div>
        <Button
          onClick={() => toast.success("Knowledge source added")}
          className="gap-1.5"
        >
          <Plus className="size-4" /> Add knowledge
        </Button>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {!sources
          ? [0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-[132px] rounded-xl" />)
          : sources.map((s) => {
              const Icon = typeIcon[s.type];
              const meta = statusMeta(s.status);
              return (
                <Card key={s.id} className="p-4 transition-all duration-150 hover:shadow-card-hover">
                  <div className="flex items-start justify-between">
                    <span className="flex size-9 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                      <Icon className="size-4.5" />
                    </span>
                    <span className="flex items-center gap-1.5 text-[12px] text-muted-foreground">
                      <StatusDot tone={meta.tone} pulse={meta.pulse} />
                      {meta.label}
                    </span>
                  </div>
                  <div className="mt-3 text-[14px] font-semibold text-foreground">{s.name}</div>
                  <div className="mt-0.5 text-[12px] text-muted-foreground">
                    {typeLabel[s.type]}
                    {s.url && <span className="ml-2 text-muted-foreground/60">{s.url}</span>}
                  </div>
                  <div className="mt-3 flex items-center justify-between text-[12px] text-muted-foreground">
                    <span>
                      <span className="font-medium text-foreground tnum">{s.indexedItems}</span>{" "}
                      items indexed
                    </span>
                    <span className="text-muted-foreground/70">{s.lastSynced}</span>
                  </div>
                  {s.errors ? (
                    <div className="mt-2 text-[12px] font-medium text-destructive">
                      {s.errors} sync errors
                    </div>
                  ) : null}
                </Card>
              );
            })}
      </div>

      <div className="mt-8">
        <h2 className="text-[15px] font-semibold text-foreground">
          Questions your receptionist couldn&apos;t answer
        </h2>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          Answer these to help your receptionist resolve more calls.
        </p>

        <div className="mt-3 overflow-hidden rounded-xl border border-border bg-card shadow-card">
          {!questions ? (
            <div className="space-y-1.5 p-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-[56px] rounded-lg" />
              ))}
            </div>
          ) : (
            <div className="divide-y divide-border">
              {questions.map((q) => (
                <div key={q.id} className="flex items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13px] font-medium text-foreground">
                      “{q.question}”
                    </p>
                    <p className="mt-0.5 text-[12px] text-muted-foreground">
                      <span className="font-medium text-warning-foreground tnum">
                        {q.affectedCalls} calls
                      </span>{" "}
                      affected · {formatRelative(q.at)}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 shrink-0"
                    onClick={() => toast.success("Answer added to knowledge")}
                  >
                    Add answer
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
