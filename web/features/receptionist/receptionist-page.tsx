"use client";

import * as React from "react";
import { toast } from "sonner";
import { Check, Clock, Loader2, Play, RotateCcw, Save, TestTube } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealReceptionistConfig } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { RealReceptionistVersion, RealTestRun } from "@/lib/api/schemas";
import type { ReceptionistConfig } from "@/lib/types";
import { formatRelative } from "@/lib/format";
import { useReceptionist } from "@/components/layout/receptionist-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";
import { Switch } from "@/components/ui/switch";
import { Separator } from "@/components/ui/separator";
import { TestExperience } from "./test-experience";

const versionBadge: Record<string, { label: string; badge: "success" | "warning" | "muted" }> = {
  DRAFT: { label: "Draft", badge: "warning" },
  PUBLISHED: { label: "Live", badge: "success" },
  ARCHIVED: { label: "Archived", badge: "muted" },
};

const testStatusBadge: Record<string, { label: string; badge: "success" | "warning" | "destructive" | "muted" | "secondary" }> = {
  QUEUED: { label: "Queued", badge: "warning" },
  RUNNING: { label: "Running", badge: "secondary" },
  COMPLETED: { label: "Completed", badge: "success" },
  FAILED: { label: "Failed", badge: "destructive" },
  CANCELLED: { label: "Cancelled", badge: "muted" },
};

const scenarioLabels: Record<string, string> = {
  booking: "Appointment booking",
  pricing: "Pricing question",
  cancellation: "Cancellation",
  reschedule: "Reschedule",
  transfer: "Human transfer",
  after_hours: "After hours",
  unknown: "Unknown question",
  custom: "Custom input",
};

export function ReceptionistPage() {
  const [config, setConfig] = React.useState<ReceptionistConfig | null>(null);
  const [skills, setSkills] = React.useState<Record<string, boolean>>({});
  const [languages, setLanguages] = React.useState<Record<string, boolean>>({});
  const [versions, setVersions] = React.useState<RealReceptionistVersion[] | null>(null);
  const [testRuns, setTestRuns] = React.useState<RealTestRun[] | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [publishing, setPublishing] = React.useState(false);
  const [testOpen, setTestOpen] = React.useState(false);
  const { status } = useReceptionist();

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.getReceptionistConfig().then(mapRealReceptionistConfig)
      : () => api.getReceptionistConfig();
    load().then((c) => {
      if (active) {
        setConfig(c);
        setSkills(Object.fromEntries(c.skills.map((s) => [s.id, s.enabled])));
        setLanguages(Object.fromEntries(c.languages.map((l) => [l.code, l.enabled])));
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const refreshVersions = React.useCallback(async () => {
    const r = await realApi.listReceptionistVersions();
    setVersions(r.items);
  }, []);

  const refreshTestRuns = React.useCallback(async () => {
    const r = await realApi.listReceptionistTestRuns();
    setTestRuns(r.items);
  }, []);

  React.useEffect(() => {
    if (!env.isLive) return;
    let active = true;
    realApi.listReceptionistVersions().then((r) => {
      if (active) setVersions(r.items);
    });
    realApi.listReceptionistTestRuns().then((r) => {
      if (active) setTestRuns(r.items);
    });
    return () => {
      active = false;
    };
  }, []);

  const buildConfig = React.useCallback((): ReceptionistConfig => {
    if (!config) return config as unknown as ReceptionistConfig;
    return {
      ...config,
      skills: config.skills.map((s) => ({ ...s, enabled: skills[s.id] ?? s.enabled })),
      languages: config.languages.map((l) => ({ ...l, enabled: languages[l.code] ?? l.enabled })),
    };
  }, [config, skills, languages]);

  const saveDraft = async () => {
    setSaving(true);
    try {
      await realApi.saveReceptionistDraft(buildConfig());
      await refreshVersions();
      toast.success("Draft saved");
    } catch {
      toast.error("Couldn't save draft");
    } finally {
      setSaving(false);
    }
  };

  const publish = async () => {
    setPublishing(true);
    try {
      await realApi.publishReceptionist();
      await refreshVersions();
      toast.success("Receptionist published");
    } catch {
      toast.error("Couldn't publish");
    } finally {
      setPublishing(false);
    }
  };

  const rollback = async (id: string) => {
    try {
      await realApi.rollbackReceptionist(id);
      await refreshVersions();
      toast.success("Rolled back");
    } catch {
      toast.error("Couldn't roll back");
    }
  };

  if (!config) {
    return (
      <div className="mx-auto max-w-[1200px] space-y-4 p-6">
        <Skeleton className="h-9 w-56" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-[180px] rounded-xl" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex size-11 items-center justify-center rounded-xl bg-primary/10 text-lg font-semibold text-primary">
            {config.name.charAt(0)}
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">
              {config.name}
            </h1>
            <p className="flex items-center gap-1.5 text-[13px] text-muted-foreground">
              <StatusDot tone={status === "live" ? "success" : "warning"} pulse={status === "live"} />
              <span className="capitalize">{status}</span>
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {env.isLive && (
            <>
              <Button variant="outline" className="gap-1.5" onClick={saveDraft} disabled={saving}>
                {saving ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />}
                Save draft
              </Button>
              <Button className="gap-1.5" onClick={publish} disabled={publishing}>
                {publishing ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />}
                Publish
              </Button>
            </>
          )}
          <Button variant="secondary" className="gap-1.5" onClick={() => setTestOpen(true)}>
            <TestTube className="size-4" /> Test receptionist
          </Button>
        </div>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Personality</CardTitle>
            <p className="text-xs text-muted-foreground">How Asha speaks to callers</p>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-2">
              {config.personality.map((p) => (
                <Badge key={p} variant="secondary" className="gap-1.5 px-2.5 py-1">
                  <Check className="size-3" /> {p}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Voice</CardTitle>
            <p className="text-xs text-muted-foreground">The voice callers hear</p>
          </CardHeader>
          <CardContent>
            <div className="flex items-center gap-3">
              <button
                onClick={() => toast.success("Playing voice preview")}
                className="flex size-10 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm transition-transform hover:scale-105"
                aria-label="Play voice preview"
              >
                <Play className="size-4 translate-x-px" fill="currentColor" />
              </button>
              <div>
                <div className="text-[14px] font-semibold text-foreground">{config.voice.name}</div>
                <div className="text-[12px] text-muted-foreground">
                  {config.voice.language} — {config.voice.gender === "female" ? "Female" : "Male"}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Languages</CardTitle>
            <p className="text-xs text-muted-foreground">Languages Asha can speak</p>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-2">
              {config.languages.map((l) => {
                const on = languages[l.code] ?? l.enabled;
                return (
                  <button
                    key={l.code}
                    onClick={() => setLanguages((prev) => ({ ...prev, [l.code]: !on }))}
                    className={cn(
                      "flex items-center gap-2 rounded-lg border px-3 py-1.5 text-[13px] font-medium transition-colors",
                      on
                        ? "border-primary/30 bg-primary/5 text-foreground"
                        : "border-border text-muted-foreground",
                    )}
                  >
                    {on && <Check className="size-3.5 text-primary" />}
                    {l.label}
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Skills</CardTitle>
            <p className="text-xs text-muted-foreground">What Asha can do</p>
          </CardHeader>
          <CardContent>
            <div className="space-y-1">
              {config.skills.map((s) => (
                <div key={s.id} className="flex items-center justify-between py-1">
                  <span className="flex items-center gap-2 text-[13px] text-foreground">
                    <Check className="size-3.5 text-success" />
                    {s.label}
                  </span>
                  <Switch
                    checked={skills[s.id] ?? s.enabled}
                    onCheckedChange={(v) => setSkills((prev) => ({ ...prev, [s.id]: v }))}
                  />
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Business hours</CardTitle>
          <p className="text-xs text-muted-foreground">When Asha answers calls</p>
        </CardHeader>
        <CardContent>
          <div className="space-y-1">
            {config.businessHours.map((day, i) => (
              <div key={day.day}>
                {i > 0 && <Separator className="my-1" />}
                <div className="flex items-center gap-4 py-1.5">
                  <span className="w-24 text-[13px] font-medium text-foreground">{day.day}</span>
                  {day.open ? (
                    <span className="flex flex-wrap gap-1.5">
                      {day.ranges.map((r, j) => (
                        <Badge key={j} variant="secondary" className="tnum">
                          {r.start} – {r.end}
                        </Badge>
                      ))}
                    </span>
                  ) : (
                    <span className="text-[13px] text-muted-foreground">Closed</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Transfer rules</CardTitle>
            <p className="text-xs text-muted-foreground">When Asha hands off to a human</p>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {config.transferRules.map((rule) => (
                <li key={rule} className="flex items-start gap-2 text-[13px] text-foreground/90">
                  <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" />
                  {rule}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>After-hours behaviour</CardTitle>
            <p className="text-xs text-muted-foreground">When the clinic is closed</p>
          </CardHeader>
          <CardContent>
            <div className="rounded-lg border border-border bg-secondary/30 p-3">
              <div className="text-[13px] font-semibold text-foreground">
                {config.afterHours.behavior}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {config.afterHours.actions.map((a) => (
                  <Badge key={a} variant="outline" className="text-[12px]">
                    {a}
                  </Badge>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {env.isLive && (
        <Card className="mt-4">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Version history</CardTitle>
              <p className="text-xs text-muted-foreground">
                Drafts, the live version, and past published versions.
              </p>
            </div>
            <Clock className="size-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            {!versions ? (
              <Skeleton className="h-[48px] rounded-lg" />
            ) : versions.length === 0 ? (
              <p className="py-4 text-center text-[13px] text-muted-foreground">
                No versions yet — save a draft to get started.
              </p>
            ) : (
              <div className="divide-y divide-border">
                {versions.map((v) => {
                  const meta = versionBadge[v.status] ?? versionBadge.DRAFT;
                  return (
                    <div key={v.id} className="flex items-center gap-3 py-2">
                      <Badge variant={meta.badge}>{meta.label}</Badge>
                      <span className="flex-1 text-[13px] text-muted-foreground">
                        {v.created_at ? formatRelative(v.created_at) : "—"}
                      </span>
                      {v.status !== "DRAFT" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-7 gap-1.5 text-muted-foreground"
                          onClick={() => rollback(v.id)}
                        >
                          <RotateCcw className="size-3.5" /> Rollback
                        </Button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {env.isLive && (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle>Recent tests</CardTitle>
            <p className="text-xs text-muted-foreground">
              Results of receptionist test runs against specific versions.
            </p>
          </CardHeader>
          <CardContent>
            {!testRuns ? (
              <Skeleton className="h-[48px] rounded-lg" />
            ) : testRuns.length === 0 ? (
              <p className="py-4 text-center text-[13px] text-muted-foreground">
                No test runs yet.
              </p>
            ) : (
              <div className="divide-y divide-border">
                {testRuns.slice(0, 10).map((r) => {
                  const meta = testStatusBadge[r.status] ?? testStatusBadge.QUEUED;
                  return (
                    <div key={r.id} className="flex items-center gap-3 py-2">
                      <Badge variant={meta.badge}>{meta.label}</Badge>
                      <span className="flex-1 truncate text-[13px] text-foreground">
                        {scenarioLabels[r.scenario_id] ?? r.scenario_id}
                      </span>
                      {r.result && (
                        <span className="text-[12px] font-medium text-muted-foreground tnum">
                          {r.result.score}/100
                        </span>
                      )}
                      <span className="text-[12px] text-muted-foreground">
                        {r.created_at ? formatRelative(r.created_at) : "—"}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <TestExperience
        open={testOpen}
        onOpenChange={setTestOpen}
        versions={versions}
        onCompleted={refreshTestRuns}
      />
    </div>
  );
}
