"use client";

import * as React from "react";
import { toast } from "sonner";
import { UserPlus } from "lucide-react";

import { api, realApi } from "@/lib/api/client";
import { mapRealTeamMember } from "@/lib/api/mappers";
import { env } from "@/lib/env";
import type { TeamMember, TeamRole } from "@/lib/types";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

const roleMeta: Record<TeamRole, { label: string; badge: "default" | "secondary" | "muted" }> = {
  owner: { label: "Owner", badge: "default" },
  admin: { label: "Admin", badge: "secondary" },
  staff: { label: "Staff", badge: "secondary" },
  viewer: { label: "Viewer", badge: "muted" },
  member: { label: "Member", badge: "muted" },
};

export function TeamPage() {
  const [members, setMembers] = React.useState<TeamMember[] | null>(null);

  React.useEffect(() => {
    let active = true;
    const load = env.isLive
      ? () => realApi.listTeam().then((r) => r.items.map(mapRealTeamMember))
      : () => api.getTeam();
    load().then((m) => {
      if (active) setMembers(m);
    });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Team</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            Who can see calls, customers and configure the receptionist.
          </p>
        </div>
        <Button className="gap-1.5" onClick={() => toast.success("Invitation sent")}>
          <UserPlus className="size-4" /> Invite member
        </Button>
      </div>

      <div className="mt-5 overflow-hidden rounded-xl border border-border bg-card shadow-card">
        {!members ? (
          <div className="space-y-1.5 p-3">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-[60px] rounded-lg" />
            ))}
          </div>
        ) : (
          <div className="divide-y divide-border">
            {members.map((m) => {
              const meta = roleMeta[m.role];
              return (
                <div key={m.id} className="flex items-center gap-3 px-4 py-3">
                  <Avatar className="size-9">
                    <AvatarFallback className="bg-secondary text-[12px] font-semibold text-secondary-foreground">
                      {m.name
                        .split(" ")
                        .slice(0, 2)
                        .map((n) => n[0])
                        .join("")}
                    </AvatarFallback>
                  </Avatar>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-[13px] font-medium text-foreground">
                      {m.name}
                      {m.status === "invited" && <Badge variant="warning">Invited</Badge>}
                    </div>
                    <div className="text-[12px] text-muted-foreground">{m.email}</div>
                  </div>
                  <Badge variant={meta.badge}>{meta.label}</Badge>
                  <span className="w-28 text-right text-[12px] text-muted-foreground">
                    {m.status === "invited" ? "Invited" : m.lastActive ? `Active ${m.lastActive}` : "Active"}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
