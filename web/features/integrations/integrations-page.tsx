"use client";

import * as React from "react";
import { toast } from "sonner";
import {
  AudioLines,
  CalendarDays,
  CreditCard,
  HardDrive,
  LayoutGrid,
  MessageCircle,
  Phone,
  PhoneCall,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

import { api, realApi } from "@/lib/api/client";
import { mapRealIntegration } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { Integration, IntegrationCategory } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";

const iconMap: Record<string, LucideIcon> = {
  calendar: CalendarDays,
  microsoft: LayoutGrid,
  whatsapp: MessageCircle,
  razorpay: CreditCard,
  phone: Phone,
  plivo: PhoneCall,
  drive: HardDrive,
  sarvam: AudioLines,
  audio: AudioLines,
  sparkles: Sparkles,
};

const categories: { key: IntegrationCategory; label: string; description: string }[] = [
  { key: "calendar", label: "Calendar", description: "Where appointments are written" },
  { key: "telephony", label: "Telephony", description: "How calls reach your receptionist" },
  { key: "messaging", label: "Messaging", description: "Confirmations and follow-ups" },
  { key: "billing", label: "Billing", description: "Payments and invoices" },
  { key: "ai", label: "AI providers", description: "STT, TTS and LLM powering the receptionist" },
];

export function IntegrationsPage() {
  const [integrations, setIntegrations] = React.useState<Integration[] | null>(null);
  const [connected, setConnected] = React.useState<Record<string, boolean>>({});

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listIntegrations().then((r) => r.items.map(mapRealIntegration))
      : () => api.getIntegrations();
    load().then((list) => {
      if (active) {
        setIntegrations(list);
        setConnected(Object.fromEntries(list.map((i) => [i.id, i.connected])));
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const toggle = (id: string, name: string, isConnecting: boolean) => {
    setConnected((prev) => ({ ...prev, [id]: isConnecting }));
    toast.success(isConnecting ? `${name} connected` : `${name} disconnected`);
  };

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Integrations</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">
          Connect the tools your receptionist works with. Providers stay swappable.
        </p>
      </div>

      {!integrations ? (
        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="h-[120px] rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="mt-6 space-y-8">
          {categories.map((cat) => {
            const items = integrations.filter((i) => i.category === cat.key);
            return (
              <div key={cat.key}>
                <div className="mb-3">
                  <h2 className="text-[15px] font-semibold text-foreground">{cat.label}</h2>
                  <p className="text-[12px] text-muted-foreground">{cat.description}</p>
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {items.map((item) => {
                    const Icon = iconMap[item.icon] ?? Sparkles;
                    const isOn = connected[item.id] ?? item.connected;
                    return (
                      <div
                        key={item.id}
                        className="rounded-xl border border-border bg-card p-4 shadow-card transition-all duration-150 hover:shadow-card-hover"
                      >
                        <div className="flex items-start justify-between">
                          <span className="flex size-9 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                            <Icon className="size-4.5" />
                          </span>
                          {isOn ? (
                            <Badge variant="success" className="gap-1">
                              <StatusDot tone="success" /> Connected
                            </Badge>
                          ) : (
                            <Badge variant="muted">Not connected</Badge>
                          )}
                        </div>
                        <div className="mt-3 text-[14px] font-semibold text-foreground">
                          {item.name}
                        </div>
                        <p className="mt-0.5 text-[12px] text-muted-foreground">
                          {item.description}
                        </p>
                        <div className="mt-3 flex items-center justify-between">
                          <span className="text-[11px] text-muted-foreground/70">
                            {item.lastSync ?? "—"}
                          </span>
                          <Button
                            size="sm"
                            variant={isOn ? "outline" : "default"}
                            className="h-7 px-2.5 text-xs"
                            onClick={() => toggle(item.id, item.name, !isOn)}
                          >
                            {isOn ? "Disconnect" : "Connect"}
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
