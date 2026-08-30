import * as React from "react";
import { cn } from "@/lib/utils";

type StatusTone = "success" | "warning" | "error" | "neutral" | "info";

const dotStyles: Record<StatusTone, string> = {
  success: "bg-success",
  warning: "bg-warning",
  error: "bg-destructive",
  neutral: "bg-muted-foreground/40",
  info: "bg-primary",
};

export function StatusDot({
  tone = "neutral",
  pulse = false,
  className,
}: {
  tone?: StatusTone;
  pulse?: boolean;
  className?: string;
}) {
  return (
    <span className={cn("relative inline-flex size-2", className)}>
      {pulse && (
        <span
          className={cn(
            "absolute inline-flex size-full animate-ping rounded-full opacity-60",
            dotStyles[tone],
          )}
        />
      )}
      <span
        className={cn("relative inline-flex size-2 rounded-full", dotStyles[tone])}
      />
    </span>
  );
}
