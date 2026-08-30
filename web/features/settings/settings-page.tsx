"use client";

import * as React from "react";

import { api, realApi } from "@/lib/api/client";
import { mapRealSettings } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { SettingsData } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-[12px] text-muted-foreground">{label}</Label>
      <Input defaultValue={value} />
    </div>
  );
}

export function SettingsPage() {
  const [data, setData] = React.useState<SettingsData | null>(null);
  const [notifs, setNotifs] = React.useState<Record<string, boolean>>({});

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.getSettings().then(mapRealSettings)
      : () => api.getSettings();
    load().then((s) => {
      if (active) {
        setData(s);
        setNotifs(Object.fromEntries(s.notifications.map((n) => [n.id, n.enabled])));
      }
    });
    return () => {
      active = false;
    };
  }, []);

  if (!data) {
    return (
      <div className="mx-auto max-w-[1200px] space-y-4 p-6">
        <Skeleton className="h-9 w-44" />
        <Skeleton className="h-[240px] rounded-xl" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Settings</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">
          Workspace and account configuration.
        </p>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Business profile</CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Business name" value={data.businessName} />
            <Field label="Address" value={data.address} />
            <Field label="Email" value={data.email} />
            <Field label="Phone" value={data.phone} />
            <Field label="Timezone" value={data.timezone} />
            <Field label="Currency" value={data.currency} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Notifications</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {data.notifications.map((n) => (
              <div key={n.id} className="flex items-center justify-between gap-4 py-2">
                <div>
                  <div className="text-[13px] font-medium text-foreground">{n.label}</div>
                  <div className="text-[12px] text-muted-foreground">{n.description}</div>
                </div>
                <Switch
                  checked={notifs[n.id] ?? n.enabled}
                  onCheckedChange={(v) => setNotifs((prev) => ({ ...prev, [n.id]: v }))}
                />
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
