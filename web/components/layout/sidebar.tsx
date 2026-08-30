"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "motion/react";
import { ChevronsUpDown, Pause, Play } from "lucide-react";

import { cn } from "@/lib/utils";
import { primaryNav, secondaryNav, type NavItem } from "@/lib/nav";
import { Brand } from "@/components/brand";
import { StatusDot } from "@/components/ui/status-dot";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Kbd } from "@/components/ui/kbd";
import { useReceptionist } from "./receptionist-status";

function NavLink({ item }: { item: NavItem }) {
  const pathname = usePathname();
  const active =
    item.href === "/"
      ? pathname === "/"
      : pathname.startsWith(item.href);
  const Icon = item.icon;

  return (
    <Link
      href={item.href}
      className={cn(
        "group relative flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium transition-colors",
        active
          ? "text-foreground"
          : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
      )}
    >
      {active && (
        <motion.span
          layoutId="nav-active"
          className="absolute inset-0 rounded-lg bg-secondary"
          transition={{ type: "spring", stiffness: 500, damping: 40 }}
        />
      )}
      <Icon
        className={cn(
          "relative z-10 size-[17px] shrink-0",
          active ? "text-primary" : "text-muted-foreground group-hover:text-foreground",
        )}
        strokeWidth={2}
      />
      <span className="relative z-10">{item.title}</span>
      {item.shortcut && (
        <Kbd className="relative z-10 ml-auto opacity-0 transition-opacity group-hover:opacity-100">
          {item.shortcut}
        </Kbd>
      )}
    </Link>
  );
}

function ReceptionistLiveCard() {
  const { status, setStatus } = useReceptionist();

  const tone =
    status === "live"
      ? "success"
      : status === "attention"
        ? "warning"
        : status === "paused"
          ? "warning"
          : "neutral";

  return (
    <div className="mt-2 rounded-xl border border-border bg-card p-2.5 shadow-card">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button className="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left transition-colors hover:bg-secondary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40">
            <StatusDot tone={tone} pulse={status === "live"} />
            <span className="flex-1 text-[13px] font-medium text-foreground">
              Receptionist
            </span>
            <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
              {status}
            </span>
            <ChevronsUpDown className="size-3.5 text-muted-foreground" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" side="top" className="w-56">
          <DropdownMenuItem onClick={() => setStatus("live")}>
            <span className="flex items-center gap-2">
              <StatusDot tone="success" pulse />
              Go live
            </span>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => setStatus("paused")}>
            <span className="flex items-center gap-2">
              <Pause className="size-3.5 text-muted-foreground" />
              Pause receptionist
            </span>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => setStatus("offline")}>
            <span className="flex items-center gap-2">
              <Play className="size-3.5 rotate-180 text-muted-foreground" />
              Take offline
            </span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="flex w-[248px] shrink-0 flex-col border-r border-sidebar-border bg-sidebar">
      <div className="flex h-14 items-center border-b border-sidebar-border px-4">
        <Brand />
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4 scrollbar-none">
        {primaryNav.map((section, i) => (
          <div key={i} className="space-y-1">
            {section.label && (
              <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {section.label}
              </div>
            )}
            {section.items.map((item) => (
              <NavLink key={item.href} item={item} />
            ))}
          </div>
        ))}

        {secondaryNav.map((section, i) => (
          <div key={i} className="space-y-1">
            {section.label && (
              <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {section.label}
              </div>
            )}
            {section.items.map((item) => (
              <NavLink key={item.href} item={item} />
            ))}
          </div>
        ))}
      </nav>

      <div className="border-t border-sidebar-border px-3 py-3">
        <ReceptionistLiveCard />
      </div>
    </aside>
  );
}
