"use client";

import { AlertTriangle, ChevronRight, Info, XCircle } from "lucide-react";

import { cn } from "@/lib/utils";
import type { AttentionItem } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const severityConfig = {
  warning: {
    icon: AlertTriangle,
    tone: "text-warning",
    bg: "bg-warning/10",
  },
  error: {
    icon: XCircle,
    tone: "text-destructive",
    bg: "bg-destructive/10",
  },
  info: {
    icon: Info,
    tone: "text-primary",
    bg: "bg-primary/10",
  },
} as const;

export function NeedsAttention({ items }: { items: AttentionItem[] }) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle>Needs your attention</CardTitle>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Things worth a quick look
          </p>
        </div>
        {items.length > 0 && (
          <span className="rounded-full bg-warning/15 px-2 py-0.5 text-xs font-medium text-warning-foreground tnum">
            {items.length}
          </span>
        )}
      </CardHeader>
      <CardContent className="space-y-2">
        {items.map((item) => {
          const config = severityConfig[item.severity];
          const Icon = config.icon;
          return (
            <div
              key={item.id}
              className="group rounded-lg border border-border bg-background/60 p-3.5 transition-colors hover:border-input"
            >
              <div className="flex items-start gap-3">
                <span
                  className={cn(
                    "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md",
                    config.bg,
                  )}
                >
                  <Icon className={cn("size-4", config.tone)} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-foreground">
                      {item.title}
                    </span>
                    <span className="shrink-0 text-[11px] text-muted-foreground">
                      {item.timestamp}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    {item.description}
                  </p>
                  {item.quote && (
                    <blockquote className="mt-2 rounded-md border-l-2 border-warning/50 bg-secondary/50 px-3 py-1.5 text-[13px] italic text-foreground/90">
                      “{item.quote}”
                    </blockquote>
                  )}
                  <div className="mt-2.5 flex items-center gap-2">
                    {item.actions.map((action, i) => (
                      <Button
                        key={i}
                        size="sm"
                        variant={action.kind === "primary" ? "default" : "outline"}
                        className="h-7 px-2.5 text-xs"
                      >
                        {action.label}
                        {action.kind === "secondary" && (
                          <ChevronRight className="size-3.5" />
                        )}
                      </Button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}
