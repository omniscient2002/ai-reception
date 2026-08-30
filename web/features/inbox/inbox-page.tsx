"use client";

import * as React from "react";
import { MessageCircle, MessageSquare, Voicemail, Send } from "lucide-react";

import { cn } from "@/lib/utils";
import { api, realApi } from "@/lib/api/client";
import { mapRealConversation, mapRealConversationDetail, mapRealCustomer } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { Channel, Conversation, Customer } from "@/lib/types";
import { formatPhone, formatRelative, formatTime } from "@/lib/format";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { StatusDot } from "@/components/ui/status-dot";

const channelIcon: Record<Channel, typeof MessageSquare> = {
  sms: MessageSquare,
  whatsapp: MessageCircle,
  voicemail: Voicemail,
};

const channelLabel: Record<Channel, string> = {
  sms: "SMS",
  whatsapp: "WhatsApp",
  voicemail: "Voicemail",
};

type FilterKey = "all" | "needs_attention" | "open" | "resolved" | "voicemail";

const filters: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "needs_attention", label: "Needs attention" },
  { key: "open", label: "Follow-ups" },
  { key: "voicemail", label: "Voicemail" },
  { key: "resolved", label: "Resolved" },
];

export function InboxPage() {
  const [conversations, setConversations] = React.useState<Conversation[] | null>(null);
  const [customers, setCustomers] = React.useState<Customer[]>([]);
  const [detail, setDetail] = React.useState<Conversation | null>(null);
  const [filter, setFilter] = React.useState<FilterKey>("all");
  const [selectedId, setSelectedId] = React.useState<string | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listConversations().then((r) => r.items.map(mapRealConversation))
      : () => api.getConversations();
    load().then((c) => {
      if (active) {
        setConversations(c);
        setSelectedId((prev) => prev ?? c[0]?.id ?? null);
      }
    });
    const loadCustomers = env.isLive
      ? () => realApi.listCustomers().then((r) => r.items.map(mapRealCustomer))
      : () => api.getCustomers();
    loadCustomers().then((c) => {
      if (active) setCustomers(c);
    });
    return () => {
      active = false;
    };
  }, []);

  React.useEffect(() => {
    if (!env.isLive || !selectedId) return;
    let active = true;
    realApi
      .getConversation(selectedId)
      .then(mapRealConversationDetail)
      .then((d) => {
        if (active) setDetail(d);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const filtered = React.useMemo(() => {
    if (!conversations) return null;
    if (filter === "all") return conversations;
    if (filter === "voicemail") return conversations.filter((c) => c.channel === "voicemail");
    return conversations.filter((c) => c.status === filter);
  }, [conversations, filter]);

  const selected = env.isLive
    ? detail && detail.id === selectedId
      ? detail
      : null
    : conversations?.find((c) => c.id === selectedId) ?? null;
  const selectedCustomer = selected
    ? customers.find((c) => c.name === selected.customerName)
    : undefined;

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] min-h-0">
      <aside className="flex w-[280px] shrink-0 flex-col border-r border-border bg-card/60">
        <div className="border-b border-border p-3">
          <h1 className="text-[15px] font-semibold text-foreground">Inbox</h1>
          <div className="mt-2 flex flex-wrap gap-1">
            {filters.map((f) => (
              <button
                key={f.key}
                onClick={() => setFilter(f.key)}
                className={cn(
                  "rounded-md px-2 py-1 text-[12px] font-medium transition-colors",
                  filter === f.key
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                )}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex-1 overflow-y-auto">
          {!filtered ? (
            <div className="space-y-1 p-2">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="skeleton h-[64px] rounded-lg" />
              ))}
            </div>
          ) : (
            filtered.map((c) => {
              const Icon = channelIcon[c.channel];
              const active = c.id === selectedId;
              return (
                <button
                  key={c.id}
                  onClick={() => setSelectedId(c.id)}
                  className={cn(
                    "flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition-colors",
                    active ? "bg-secondary/60" : "hover:bg-secondary/40",
                  )}
                >
                  <Avatar className="mt-0.5 size-8">
                    <AvatarFallback className="bg-secondary text-[11px] text-secondary-foreground">
                      {c.customerName.charAt(0)}
                    </AvatarFallback>
                  </Avatar>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate text-[13px] font-medium text-foreground">
                        {c.customerName}
                      </span>
                      {c.unread && <span className="size-1.5 shrink-0 rounded-full bg-primary" />}
                      <Icon className="ml-auto size-3 shrink-0 text-muted-foreground/60" />
                    </div>
                    <p className="truncate text-[12px] text-muted-foreground">{c.preview}</p>
                    <div className="mt-0.5 text-[11px] text-muted-foreground/70">
                      {formatRelative(c.lastAt)}
                    </div>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        {selected ? (
          <>
            <div className="flex items-center gap-2.5 border-b border-border px-4 py-3">
              <Avatar className="size-8">
                <AvatarFallback className="bg-secondary text-[11px] text-secondary-foreground">
                  {selected.customerName.charAt(0)}
                </AvatarFallback>
              </Avatar>
              <div className="min-w-0 flex-1">
                <div className="text-[13px] font-semibold text-foreground">
                  {selected.customerName}
                </div>
                <div className="flex items-center gap-1.5 text-[12px] text-muted-foreground">
                  {channelLabel[selected.channel]} · {formatPhone(selected.phone)}
                </div>
              </div>
              <Badge
                variant={
                  selected.status === "needs_attention"
                    ? "warning"
                    : selected.status === "resolved"
                      ? "success"
                      : "muted"
                }
              >
                {selected.status.replace("_", " ")}
              </Badge>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
              {selected.messages.map((m) => {
                const mine = m.from === "business";
                return (
                  <div key={m.id} className={cn("flex", mine ? "justify-start" : "justify-end")}>
                    <div
                      className={cn(
                        "max-w-[70%] rounded-xl px-3 py-2 text-[13px]",
                        mine
                          ? "rounded-tl-sm border border-border bg-card text-foreground shadow-card"
                          : "rounded-tr-sm bg-primary/10 text-foreground",
                      )}
                    >
                      <p className="leading-relaxed">{m.body}</p>
                      <div className="mt-1 text-right text-[10px] text-muted-foreground/70">
                        {formatTime(m.at)}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center gap-2 border-t border-border p-3">
              <input
                placeholder={`Reply as ${"Asha"}…`}
                className="h-9 flex-1 rounded-lg border border-input bg-card px-3 text-[13px] shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
              />
              <button
                className="flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm transition-transform hover:scale-105 active:scale-95"
                aria-label="Send"
              >
                <Send className="size-4" />
              </button>
            </div>
          </>
        ) : (
          <div className="flex flex-1 items-center justify-center text-[13px] text-muted-foreground">
            Select a conversation
          </div>
        )}
      </section>

      <aside className="hidden w-[260px] shrink-0 flex-col border-l border-border bg-card/60 lg:flex">
        {selectedCustomer ? (
          <div className="p-4">
            <div className="flex items-center gap-2.5">
              <Avatar className="size-9">
                <AvatarFallback className="bg-primary/10 text-primary">
                  {selectedCustomer.name.charAt(0)}
                </AvatarFallback>
              </Avatar>
              <div>
                <div className="flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
                  {selectedCustomer.name}
                  {selectedCustomer.isNew && <Badge variant="muted">New</Badge>}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {selectedCustomer.status}
                </div>
              </div>
            </div>

            <dl className="mt-4 space-y-2 text-[12px]">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Calls</span>
                <span className="font-medium text-foreground">{selectedCustomer.calls}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Appointments</span>
                <span className="font-medium text-foreground">
                  {selectedCustomer.appointments}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Value</span>
                <span className="font-medium text-foreground">{selectedCustomer.value}</span>
              </div>
            </dl>

            {selectedCustomer.tags.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1">
                {selectedCustomer.tags.map((t) => (
                  <Badge key={t} variant="secondary" className="text-[11px]">
                    {t}
                  </Badge>
                ))}
              </div>
            )}

            {selectedCustomer.followUps.length > 0 && (
              <div className="mt-4 rounded-lg border border-warning/30 bg-warning/5 p-2.5">
                <div className="flex items-center gap-1 text-[11px] font-semibold text-warning-foreground">
                  <StatusDot tone="warning" /> Follow-up
                </div>
                <p className="mt-1 text-[12px] text-foreground">
                  {selectedCustomer.followUps[0]}
                </p>
              </div>
            )}
          </div>
        ) : (
          <div className="p-4 text-center text-[12px] text-muted-foreground">
            No customer context
          </div>
        )}
      </aside>
    </div>
  );
}
