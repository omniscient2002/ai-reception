"use client";

import * as React from "react";
import {
  BellRing,
  CalendarCheck,
  PhoneCall,
  Search,
  StickyNote,
  Tag,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealCustomer } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { Customer, CustomerStatus, CustomerActivity } from "@/lib/types";
import { formatPhone, formatRelative } from "@/lib/format";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";

const statusMeta: Record<
  CustomerStatus,
  { label: string; badge: "success" | "warning" | "muted"; tone: "success" | "warning" | "neutral" }
> = {
  active: { label: "Active", badge: "success", tone: "success" },
  lead: { label: "Lead", badge: "warning", tone: "warning" },
  inactive: { label: "Inactive", badge: "muted", tone: "neutral" },
};

const activityIcon: Record<CustomerActivity["type"], LucideIcon> = {
  call: PhoneCall,
  appointment: CalendarCheck,
  note: StickyNote,
  follow_up: BellRing,
  tag: Tag,
};

function LabelValue({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </div>
      <div className="mt-0.5 text-[13px] text-foreground">{value}</div>
    </div>
  );
}

function CustomerDetail({ customer, onOpenChange }: { customer: Customer | null; onOpenChange: (o: boolean) => void }) {
  if (!customer) return null;
  const meta = statusMeta[customer.status];

  return (
    <Sheet open={!!customer} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-[560px]">
        <SheetHeader className="pr-8">
          <div className="flex items-center gap-3">
            <Avatar className="size-12">
              <AvatarFallback className="bg-primary/10 text-primary">
                {customer.name.charAt(0)}
              </AvatarFallback>
            </Avatar>
            <div>
              <div className="flex items-center gap-2">
                <SheetTitle>{customer.name}</SheetTitle>
                <Badge variant={meta.badge}>{meta.label}</Badge>
              </div>
              <div className="mt-0.5 text-[13px] text-muted-foreground">
                {formatPhone(customer.phone)}
                {customer.email && <> · {customer.email}</>}
              </div>
            </div>
          </div>
        </SheetHeader>

        <div className="space-y-5 px-6 pb-6">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl border border-border p-4 sm:grid-cols-3">
            <LabelValue label="Calls" value={customer.calls} />
            <LabelValue label="Appointments" value={customer.appointments} />
            <LabelValue label="Lifetime value" value={customer.value} />
          </dl>

          {customer.tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {customer.tags.map((t) => (
                <Badge key={t} variant="secondary">
                  {t}
                </Badge>
              ))}
            </div>
          )}

          {customer.notes && (
            <div className="rounded-xl border border-border bg-secondary/30 p-3.5">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                <StickyNote className="size-3.5" /> Notes
              </div>
              <p className="mt-1 text-[13px] text-foreground">{customer.notes}</p>
            </div>
          )}

          {customer.followUps.length > 0 && (
            <div className="rounded-xl border border-warning/30 bg-warning/5 p-3.5">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-warning-foreground">
                <BellRing className="size-3.5" /> Follow-ups
              </div>
              <ul className="mt-1.5 space-y-1">
                {customer.followUps.map((f) => (
                  <li key={f} className="flex items-center gap-2 text-[13px] text-foreground">
                    <span className="size-1 rounded-full bg-warning" />
                    {f}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Activity
            </div>
            <ol className="mt-2 space-y-0">
              {customer.activity.map((a, i) => {
                const Icon = activityIcon[a.type];
                const isLast = i === customer.activity.length - 1;
                return (
                  <li key={a.id} className="relative flex gap-3 pb-4 last:pb-0">
                    {!isLast && (
                      <span className="absolute left-[15px] top-8 h-full w-px bg-border" />
                    )}
                    <span className="z-10 flex size-8 shrink-0 items-center justify-center rounded-full border border-border bg-card text-muted-foreground">
                      <Icon className="size-4" />
                    </span>
                    <div className="min-w-0 flex-1 pt-0.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-[13px] font-medium text-foreground">{a.label}</span>
                        <span className="shrink-0 text-[11px] text-muted-foreground">
                          {formatRelative(a.at)}
                        </span>
                      </div>
                      {a.detail && (
                        <p className="text-[12px] text-muted-foreground">{a.detail}</p>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function CustomersPage() {
  const [customers, setCustomers] = React.useState<Customer[] | null>(null);
  const [query, setQuery] = React.useState("");
  const [status, setStatus] = React.useState<CustomerStatus | "all">("all");
  const [selected, setSelected] = React.useState<Customer | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listCustomers().then((r) => r.items.map(mapRealCustomer))
      : () => api.getCustomers();
    load().then((c) => {
      if (active) setCustomers(c);
    });
    return () => {
      active = false;
    };
  }, []);

  const filtered = React.useMemo(() => {
    if (!customers) return null;
    const q = query.toLowerCase();
    return customers
      .filter((c) => status === "all" || c.status === status)
      .filter(
        (c) =>
          !q ||
          c.name.toLowerCase().includes(q) ||
          c.phone.includes(q) ||
          c.tags.some((t) => t.toLowerCase().includes(q)),
      )
      .sort((a, b) => b.lastContact.localeCompare(a.lastContact));
  }, [customers, query, status]);

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Customers</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">
          Everyone your receptionist has spoken with, remembered and followed up.
        </p>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search customers…"
            className="h-9 w-full rounded-lg border border-input bg-card pl-8 pr-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
          />
        </div>

        <div className="flex items-center gap-1 rounded-lg bg-secondary p-0.5">
          {(["all", "active", "lead", "inactive"] as const).map((s) => (
            <button
              key={s}
              onClick={() => setStatus(s)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium capitalize transition-colors",
                status === s
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {s === "all" ? "All" : s}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4 overflow-hidden rounded-xl border border-border bg-card shadow-card">
        {!filtered ? (
          <div className="space-y-1.5 p-3">
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-[60px] rounded-lg" />
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <p className="px-6 py-16 text-center text-[13px] text-muted-foreground">
            No customers match your search.
          </p>
        ) : (
          <div className="divide-y divide-border">
            {filtered.map((c) => {
              const meta = statusMeta[c.status];
              return (
                <button
                  key={c.id}
                  onClick={() => setSelected(c)}
                  className="group flex w-full items-center gap-4 px-4 py-3 text-left transition-colors hover:bg-secondary/40"
                >
                  <Avatar className="size-9">
                    <AvatarFallback className="bg-secondary text-[12px] font-semibold text-secondary-foreground">
                      {c.name
                        .split(" ")
                        .slice(0, 2)
                        .map((n) => n[0])
                        .join("")}
                    </AvatarFallback>
                  </Avatar>
                  <div className="w-[190px] shrink-0">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate text-[13px] font-medium text-foreground">
                        {c.name}
                      </span>
                      {c.isNew && <Badge variant="muted">New</Badge>}
                    </div>
                    <div className="text-[12px] text-muted-foreground">
                      {formatPhone(c.phone)}
                    </div>
                  </div>
                  <div className="hidden min-w-0 flex-1 flex-wrap gap-1 md:flex">
                    {c.tags.slice(0, 3).map((t) => (
                      <Badge key={t} variant="secondary" className="text-[11px]">
                        {t}
                      </Badge>
                    ))}
                  </div>
                  <div className="ml-auto flex items-center gap-4">
                    <span className="hidden w-16 text-right text-[13px] font-semibold text-foreground sm:block">
                      {c.value}
                    </span>
                    <span className="flex w-20 items-center justify-end gap-1.5 text-[12px] text-muted-foreground">
                      <StatusDot tone={meta.tone} />
                      {meta.label}
                    </span>
                    <span className="hidden w-24 text-right text-[12px] text-muted-foreground lg:block">
                      {c.lastContact ? formatRelative(c.lastContact) : "—"}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <CustomerDetail
        customer={selected}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
      />
    </div>
  );
}
