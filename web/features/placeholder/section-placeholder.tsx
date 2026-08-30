import type { LucideIcon } from "lucide-react";
import {
  CreditCard,
  Phone,
  Plug,
  Settings,
  UserPlus,
  Construction,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";

interface SectionMeta {
  title: string;
  description: string;
  icon: LucideIcon;
  highlights: string[];
}

const sections: Record<string, SectionMeta> = {
  integrations: {
    title: "Integrations",
    description: "Connect the tools your business already uses.",
    icon: Plug,
    highlights: ["Google Calendar", "WhatsApp", "Razorpay"],
  },
  "phone-numbers": {
    title: "Phone numbers",
    description: "Manage the numbers your customers can call.",
    icon: Phone,
    highlights: ["Port or provision numbers", "Route calls per business"],
  },
  team: {
    title: "Team",
    description: "Invite your staff and control what they can see.",
    icon: UserPlus,
    highlights: ["Roles and permissions", "Transfer handoff"],
  },
  billing: {
    title: "Billing",
    description: "Plans, usage and invoices.",
    icon: CreditCard,
    highlights: ["Usage metering", "Razorpay payments"],
  },
  settings: {
    title: "Settings",
    description: "Workspace and account configuration.",
    icon: Settings,
    highlights: ["Business profile", "Security and access"],
  },
};

export function SectionPlaceholder({ slug }: { slug: string }) {
  const meta = sections[slug];
  if (!meta) return null;
  const Icon = meta.icon;

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            {meta.title}
          </h1>
          <p className="mt-1 max-w-lg text-[14px] text-muted-foreground">
            {meta.description}
          </p>
        </div>
        <Badge variant="muted" className="gap-1.5">
          <Construction className="size-3" />
          Coming soon
        </Badge>
      </div>

      <Card className="mt-6 max-w-lg p-6">
        <span className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <Icon className="size-5" />
        </span>
        <h3 className="mt-3 text-[15px] font-semibold text-foreground">
          {meta.title} is on the way
        </h3>
        <p className="mt-1 text-[13px] text-muted-foreground">
          This section is part of an upcoming milestone. Here&apos;s what it will
          include:
        </p>
        <ul className="mt-3 space-y-1.5">
          {meta.highlights.map((h) => (
            <li
              key={h}
              className="flex items-center gap-2 text-[13px] text-foreground/80"
            >
              <span className="size-1 rounded-full bg-primary" />
              {h}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
