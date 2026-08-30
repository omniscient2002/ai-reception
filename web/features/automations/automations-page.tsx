"use client";

import * as React from "react";
import { toast } from "sonner";
import { env } from "@/lib/env";
import { LiveUnavailable } from "@/components/live-unavailable";
import {
  Bell,
  CalendarX,
  PhoneMissed,
  Plus,
  Send,
  Sparkles,
  UserPlus,
  Zap,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";

type StepKind = "trigger" | "action";

interface WorkflowStep {
  id: string;
  kind: StepKind;
  label: string;
  description: string;
  icon: LucideIcon;
}

interface Workflow {
  id: string;
  name: string;
  runs: number;
  enabled: boolean;
  steps: WorkflowStep[];
}

const workflows: Workflow[] = [
  {
    id: "wf-booking",
    name: "Appointment booked",
    runs: 214,
    enabled: true,
    steps: [
      { id: "s1", kind: "trigger", label: "When · Appointment booked", description: "A new appointment is confirmed", icon: Sparkles },
      { id: "s2", kind: "action", label: "Send SMS", description: "Confirmation message to the caller", icon: Send },
      { id: "s3", kind: "action", label: "Create customer", description: "Add to CRM if new", icon: UserPlus },
      { id: "s4", kind: "action", label: "Notify team", description: "Alert the front desk", icon: Bell },
    ],
  },
  {
    id: "wf-cancel",
    name: "Appointment cancelled",
    runs: 31,
    enabled: true,
    steps: [
      { id: "s1", kind: "trigger", label: "When · Appointment cancelled", description: "A booking is cancelled", icon: CalendarX },
      { id: "s2", kind: "action", label: "Send cancellation SMS", description: "Confirm the cancellation", icon: Send },
      { id: "s3", kind: "action", label: "Release the slot", description: "Free the calendar for others", icon: Sparkles },
    ],
  },
  {
    id: "wf-missed",
    name: "Missed call",
    runs: 18,
    enabled: false,
    steps: [
      { id: "s1", kind: "trigger", label: "When · Call missed", description: "A call is not answered", icon: PhoneMissed },
      { id: "s2", kind: "action", label: "Send callback SMS", description: "Offer a call back", icon: Send },
    ],
  },
];

export function AutomationsPage() {
  const [selectedId, setSelectedId] = React.useState(workflows[0]!.id);
  const [enabled, setEnabled] = React.useState<Record<string, boolean>>(
    Object.fromEntries(workflows.map((w) => [w.id, w.enabled])),
  );

  const selected = workflows.find((w) => w.id === selectedId) ?? workflows[0]!;

  if (env.isLive) return <LiveUnavailable title="Automations" />;

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Automations</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            Things that happen automatically after a call or booking.
          </p>
        </div>
        <Button
          className="gap-1.5"
          onClick={() => toast.success("New automation created")}
        >
          <Plus className="size-4" /> New automation
        </Button>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-[280px_1fr]">
        <div className="space-y-2">
          {workflows.map((w) => (
            <button
              key={w.id}
              onClick={() => setSelectedId(w.id)}
              className={cn(
                "flex w-full items-center gap-3 rounded-xl border p-3 text-left transition-colors",
                selectedId === w.id
                  ? "border-primary/30 bg-primary/5"
                  : "border-border hover:border-input",
              )}
            >
              <span className="flex size-8 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                <Zap className="size-4" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-medium text-foreground">{w.name}</div>
                <div className="text-[11px] text-muted-foreground">
                  <span className="tnum">{w.runs}</span> runs this month
                </div>
              </div>
              <Switch
                checked={enabled[w.id] ?? w.enabled}
                onCheckedChange={(v) => setEnabled((prev) => ({ ...prev, [w.id]: v }))}
              />
            </button>
          ))}
        </div>

        <Card className="p-6">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[15px] font-semibold text-foreground">{selected.name}</h2>
              <p className="text-[12px] text-muted-foreground">
                Runs automatically when the trigger fires
              </p>
            </div>
            <Badge variant={enabled[selected.id] ? "success" : "muted"}>
              {enabled[selected.id] ? "Active" : "Paused"}
            </Badge>
          </div>

          <div className="mt-6">
            {selected.steps.map((step, i) => {
              const Icon = step.icon;
              const isTrigger = step.kind === "trigger";
              const isLast = i === selected.steps.length - 1;
              return (
                <div key={step.id} className="flex">
                  <div className="flex flex-col items-center">
                    <span
                      className={cn(
                        "flex size-9 items-center justify-center rounded-lg border",
                        isTrigger
                          ? "border-primary/30 bg-primary/10 text-primary"
                          : "border-border bg-card text-muted-foreground",
                      )}
                    >
                      <Icon className="size-4" />
                    </span>
                    {!isLast && <span className="my-1 w-px flex-1 bg-border" />}
                  </div>
                  <div className="ml-3 pb-5">
                    <div className="text-[13px] font-semibold text-foreground">{step.label}</div>
                    <div className="text-[12px] text-muted-foreground">{step.description}</div>
                  </div>
                </div>
              );
            })}
          </div>

          <Button
            variant="outline"
            size="sm"
            className="gap-1.5"
            onClick={() => toast.success("Action added")}
          >
            <Plus className="size-3.5" /> Add action
          </Button>
        </Card>
      </div>
    </div>
  );
}
