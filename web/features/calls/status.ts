import type { CallStatus, Sentiment } from "@/lib/types";

export type { CallStatus, Sentiment };

export type Tone = "success" | "warning" | "error" | "neutral" | "info";

export const statusMeta: Record<
  CallStatus,
  {
    label: string;
    tone: Tone;
    badge: "success" | "warning" | "destructive" | "muted" | "secondary";
    pulse?: boolean;
  }
> = {
  live: { label: "Live", tone: "success", badge: "success", pulse: true },
  completed: { label: "Completed", tone: "success", badge: "success" },
  missed: { label: "Missed", tone: "warning", badge: "warning" },
  failed: { label: "Failed", tone: "error", badge: "destructive" },
  transferred: { label: "Transferred", tone: "info", badge: "secondary" },
  voicemail: { label: "Voicemail", tone: "neutral", badge: "muted" },
};

export const sentimentMeta: Record<
  Sentiment,
  { label: string; tone: Tone }
> = {
  positive: { label: "Positive", tone: "success" },
  neutral: { label: "Neutral", tone: "neutral" },
  negative: { label: "Negative", tone: "error" },
};
