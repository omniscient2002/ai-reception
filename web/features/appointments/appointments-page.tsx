"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight, Sparkles } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealAppointment } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { Appointment, AppointmentStatus } from "@/lib/types";
import { formatTime } from "@/lib/format";
import {
  getMonth,
  getWeek,
  istDateKey,
  istDateLabel,
  istHourMinute,
  type Day,
} from "@/lib/calendar";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { StatusDot } from "@/components/ui/status-dot";
import { Separator } from "@/components/ui/separator";

const statusMeta: Record<
  AppointmentStatus,
  { label: string; badge: "success" | "warning" | "muted" | "secondary" | "destructive"; tone: "success" | "warning" | "neutral" | "info" }
> = {
  confirmed: { label: "Confirmed", badge: "success", tone: "success" },
  pending: { label: "Pending", badge: "warning", tone: "warning" },
  cancelled: { label: "Cancelled", badge: "muted", tone: "neutral" },
  rescheduled: { label: "Rescheduled", badge: "secondary", tone: "info" },
  completed: { label: "Completed", badge: "muted", tone: "neutral" },
};

const DAY_START_MIN = 9 * 60;
const DAY_END_MIN = 18 * 60;
const PX_PER_MIN = 1;
const COLUMN_HEIGHT = (DAY_END_MIN - DAY_START_MIN) * PX_PER_MIN;

function AppointmentBlock({
  appt,
  onClick,
}: {
  appt: Appointment;
  onClick: () => void;
}) {
  const { hour, minute } = istHourMinute(appt.startAt);
  const startMin = hour * 60 + minute;
  const durMin = Math.max(15, (new Date(appt.endAt).getTime() - new Date(appt.startAt).getTime()) / 60000);
  const top = Math.max(0, (startMin - DAY_START_MIN) * PX_PER_MIN);
  const height = Math.max(26, durMin * PX_PER_MIN);
  const meta = statusMeta[appt.status];
  const muted = appt.status === "cancelled";

  return (
    <button
      onClick={onClick}
      className={cn(
        "absolute inset-x-1 overflow-hidden rounded-md border px-2 py-1 text-left transition-shadow hover:shadow-card-hover",
        muted ? "border-border bg-secondary/40 opacity-60" : "border-primary/20 bg-primary/[0.06] hover:bg-primary/[0.1]",
      )}
      style={{ top, height }}
    >
      <div className="flex items-center gap-1.5">
        <span className={cn("truncate text-[12px] font-semibold", muted ? "line-through" : "text-foreground")}>
          {formatTime(appt.startAt)}
        </span>
        <span className="truncate text-[11px] text-muted-foreground">{appt.customerName}</span>
      </div>
      <div className="mt-0.5 flex items-center gap-1">
        <StatusDot tone={meta.tone} />
        <span className="truncate text-[11px] text-muted-foreground">{appt.type}</span>
        {appt.bookedBy === "ai" && (
          <Sparkles className="ml-auto size-3 shrink-0 text-primary/70" />
        )}
      </div>
    </button>
  );
}

function AppointmentDetail({
  appt,
  onOpenChange,
}: {
  appt: Appointment | null;
  onOpenChange: (o: boolean) => void;
}) {
  if (!appt) return null;
  const meta = statusMeta[appt.status];
  return (
    <Sheet open={!!appt} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full sm:max-w-[440px]">
        <SheetHeader className="pr-8">
          <SheetTitle>{appt.type}</SheetTitle>
          <p className="text-[13px] text-muted-foreground">
            {istDateLabel(new Date(appt.startAt))} · {formatTime(appt.startAt)} –{" "}
            {formatTime(appt.endAt)}
          </p>
        </SheetHeader>
        <div className="space-y-4 px-6 pb-6">
          <Badge variant={meta.badge}>{meta.label}</Badge>

          <div className="space-y-2 rounded-xl border border-border p-4 text-[13px]">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Customer</span>
              <span className="font-medium text-foreground">{appt.customerName}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Doctor</span>
              <span className="font-medium text-foreground">{appt.doctor}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Booked by</span>
              <span className="flex items-center gap-1 font-medium text-foreground">
                {appt.bookedBy === "ai" ? (
                  <>
                    <Sparkles className="size-3.5 text-primary" /> AI receptionist
                  </>
                ) : (
                  "Staff"
                )}
              </span>
            </div>
            <Separator />
            <div className="flex justify-between">
              <span className="text-muted-foreground">Confirmation</span>
              <span className="font-medium capitalize text-foreground">
                {appt.confirmationStatus}
              </span>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function AppointmentsPage() {
  const [appointments, setAppointments] = React.useState<Appointment[]>([]);
  const [view, setView] = React.useState<"day" | "week" | "month">("week");
  const [weekOffset, setWeekOffset] = React.useState(0);
  const [monthOffset, setMonthOffset] = React.useState(0);
  const [selected, setSelected] = React.useState<Appointment | null>(null);
  const [dayKey, setDayKey] = React.useState<string | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listAppointments().then((r) => r.items.map(mapRealAppointment))
      : () => api.getAppointments();
    load().then((a) => {
      if (active) setAppointments(a);
    });
    return () => {
      active = false;
    };
  }, []);

  const week = React.useMemo(() => getWeek(weekOffset), [weekOffset]);
  const month = React.useMemo(() => getMonth(monthOffset), [monthOffset]);
  const todayKey = week.find((d) => d.isToday)?.key ?? getWeek(0).find((d) => d.isToday)?.key ?? "";

  const byDay = React.useMemo(() => {
    const map = new Map<string, Appointment[]>();
    for (const a of appointments) {
      const key = istDateKey(a.startAt);
      const list = map.get(key) ?? [];
      list.push(a);
      map.set(key, list);
    }
    for (const list of map.values()) {
      list.sort((a, b) => a.startAt.localeCompare(b.startAt));
    }
    return map;
  }, [appointments]);

  const goToday = () => {
    setWeekOffset(0);
    setMonthOffset(0);
    setDayKey(null);
  };

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2">
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Appointments</h1>
      </div>
      <div className="flex items-center gap-1.5">
        <button
          onClick={goToday}
          className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-[12px] font-medium text-foreground shadow-sm hover:bg-secondary"
        >
          Today
        </button>
        <div className="flex items-center rounded-lg border border-border bg-card shadow-sm">
          <button
            onClick={() => (view === "month" ? setMonthOffset((o) => o - 1) : setWeekOffset((o) => o - 1))}
            className="flex size-8 items-center justify-center rounded-l-lg text-muted-foreground hover:bg-secondary"
            aria-label="Previous"
          >
            <ChevronLeft className="size-4" />
          </button>
          <span className="min-w-[130px] px-1 text-center text-[13px] font-medium text-foreground">
            {view === "month" ? month.title : undefined}
            {view === "week" &&
              `${new Intl.DateTimeFormat("en-IN", { month: "short" }).format(new Date(week[0].key))} ${week[0].dayNum} – ${new Intl.DateTimeFormat("en-IN", { month: "short" }).format(new Date(week[6].key))} ${week[6].dayNum}`}
          </span>
          <button
            onClick={() => (view === "month" ? setMonthOffset((o) => o + 1) : setWeekOffset((o) => o + 1))}
            className="flex size-8 items-center justify-center rounded-r-lg text-muted-foreground hover:bg-secondary"
            aria-label="Next"
          >
            <ChevronRight className="size-4" />
          </button>
        </div>
        <div className="flex items-center rounded-lg bg-secondary p-0.5">
          {(["day", "week", "month"] as const).map((v) => (
            <button
              key={v}
              onClick={() => setView(v)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium capitalize transition-colors",
                view === v ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
    </div>
  );

  const hourLines = (
    <div className="absolute inset-0">
      {Array.from({ length: 10 }, (_, i) => (
        <div
          key={i}
          className="absolute inset-x-0 border-t border-border/60"
          style={{ top: i * 60 }}
        />
      ))}
    </div>
  );

  const renderDayColumn = (day: Day | null) => {
    if (!day) return <div className="relative h-[540px] border-l border-border" />;
    const list = byDay.get(day.key) ?? [];
    return (
      <div className="relative border-l border-border" style={{ height: COLUMN_HEIGHT }}>
        {hourLines}
        {list.map((a) => (
          <AppointmentBlock key={a.id} appt={a} onClick={() => setSelected(a)} />
        ))}
      </div>
    );
  };

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      {header}

      <div className="mt-5 overflow-hidden rounded-xl border border-border bg-card shadow-card">
        {view === "week" && (
          <>
            <div className="flex border-b border-border">
              <div className="w-14 shrink-0" />
              <div className="grid flex-1 grid-cols-7">
                {week.map((d) => (
                  <div key={d.key} className="border-l border-border px-2 py-2 text-center first:border-l-0">
                    <div className="text-[11px] font-medium uppercase text-muted-foreground">{d.weekday}</div>
                    <div
                      className={cn(
                        "mx-auto mt-0.5 flex size-7 items-center justify-center rounded-full text-[13px] font-semibold",
                        d.isToday ? "bg-primary text-primary-foreground" : "text-foreground",
                      )}
                    >
                      {d.dayNum}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <div className="flex overflow-x-auto">
              <div className="w-14 shrink-0">
                {Array.from({ length: 10 }, (_, i) => (
                  <div key={i} className="relative h-[60px] pr-2 text-right text-[10px] text-muted-foreground/70">
                    <span className="absolute right-0 -top-1.5">{`${9 + i}:00`}</span>
                  </div>
                ))}
              </div>
              <div className="grid flex-1 grid-cols-7">
                {week.map((d) => renderDayColumn(d))}
              </div>
            </div>
          </>
        )}

        {view === "day" && (
          <>
            <div className="border-b border-border px-4 py-2 text-center text-[13px] font-semibold text-foreground">
              {istDateLabel(new Date(dayKey ?? todayKey))}
            </div>
            <div className="flex">
              <div className="w-14 shrink-0">
                {Array.from({ length: 10 }, (_, i) => (
                  <div key={i} className="relative h-[60px] pr-2 text-right text-[10px] text-muted-foreground/70">
                    <span className="absolute right-0 -top-1.5">{`${9 + i}:00`}</span>
                  </div>
                ))}
              </div>
              <div className="relative flex-1 border-l border-border" style={{ height: COLUMN_HEIGHT }}>
                {hourLines}
                {(byDay.get(dayKey ?? todayKey) ?? []).map((a) => (
                  <AppointmentBlock key={a.id} appt={a} onClick={() => setSelected(a)} />
                ))}
              </div>
            </div>
          </>
        )}

        {view === "month" && (
          <div className="grid grid-cols-7">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
              <div key={d} className="border-b border-border px-2 py-1.5 text-center text-[11px] font-medium uppercase text-muted-foreground">
                {d}
              </div>
            ))}
            {month.days.map((d, i) =>
              d ? (
                <button
                  key={i}
                  onClick={() => {
                    setView("day");
                    setDayKey(d.key);
                  }}
                  className="min-h-[88px] border-b border-l border-border p-1.5 text-left transition-colors hover:bg-secondary/40"
                >
                  <span
                    className={cn(
                      "inline-flex size-6 items-center justify-center rounded-full text-[12px] font-medium",
                      d.isToday ? "bg-primary text-primary-foreground" : "text-foreground",
                    )}
                  >
                    {d.dayNum}
                  </span>
                  <div className="mt-1 space-y-0.5">
                    {(byDay.get(d.key) ?? []).slice(0, 2).map((a) => (
                      <div
                        key={a.id}
                        className={cn(
                          "flex items-center gap-1 truncate rounded px-1 py-0.5 text-[10px] font-medium",
                          a.status === "cancelled"
                            ? "bg-secondary text-muted-foreground line-through"
                            : "bg-primary/10 text-primary",
                        )}
                      >
                        <span className="tnum">{formatTime(a.startAt)}</span>
                        <span className="truncate">{a.customerName.split(" ")[0]}</span>
                      </div>
                    ))}
                    {(byDay.get(d.key) ?? []).length > 2 && (
                      <div className="px-1 text-[10px] text-muted-foreground">
                        +{(byDay.get(d.key) ?? []).length - 2} more
                      </div>
                    )}
                  </div>
                </button>
              ) : (
                <div key={i} className="min-h-[88px] border-b border-l border-border bg-secondary/20" />
              ),
            )}
          </div>
        )}
      </div>

      <AppointmentDetail
        appt={selected}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
      />
    </div>
  );
}
