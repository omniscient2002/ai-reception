"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Bell, ChevronDown, HelpCircle, Search } from "lucide-react";

import { primaryNav, secondaryNav } from "@/lib/nav";
import { api } from "@/lib/api/client";
import { StatusDot } from "@/components/ui/status-dot";
import { Kbd } from "@/components/ui/kbd";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { initials } from "@/lib/format";
import { useCommandPalette } from "./command-palette";

function usePageTitle() {
  const pathname = usePathname();
  const all = [...primaryNav, ...secondaryNav].flatMap((s) => s.items);
  const match = all.find(
    (i) =>
      i.href === "/" ? pathname === "/" : pathname.startsWith(i.href),
  );
  return match?.title ?? "Overview";
}

export function Header() {
  const title = usePageTitle();
  const { open } = useCommandPalette();
  const [liveCount, setLiveCount] = React.useState(0);

  React.useEffect(() => {
    let mounted = true;
    api.getLiveCalls().then((calls) => {
      if (mounted) setLiveCount(calls.length);
    });
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <header className="flex h-14 shrink-0 items-center gap-4 border-b border-border bg-card/80 px-5 backdrop-blur-sm">
      <div className="flex min-w-0 items-center gap-3">
        <nav className="flex items-center gap-1.5 text-[13px] text-muted-foreground">
          <span className="font-medium text-foreground">{title}</span>
        </nav>
      </div>

      <div className="flex flex-1 items-center justify-center">
        <button
          onClick={open}
          className="group flex h-8 w-full max-w-sm items-center gap-2 rounded-lg border border-border bg-background px-2.5 text-[13px] text-muted-foreground shadow-sm transition-colors hover:border-input hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
        >
          <Search className="size-3.5" />
          <span className="flex-1 text-left">Search anything…</span>
          <Kbd className="transition-colors group-hover:border-border">⌘K</Kbd>
        </button>
      </div>

      <div className="flex items-center gap-1">
        {liveCount > 0 && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Link
                href="/calls"
                className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[12px] font-medium text-success hover:bg-secondary"
              >
                <StatusDot tone="success" pulse />
                <span className="tnum">{liveCount} live</span>
              </Link>
            </TooltipTrigger>
            <TooltipContent side="bottom">
              {liveCount} call{liveCount === 1 ? "" : "s"} happening now
            </TooltipContent>
          </Tooltip>
        )}

        <Tooltip>
          <TooltipTrigger asChild>
            <button className="relative flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground">
              <Bell className="size-4" />
              <span className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-destructive" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="bottom">Notifications</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger asChild>
            <button className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground">
              <HelpCircle className="size-4" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="bottom">
            Help & shortcuts <Kbd className="ml-1">?</Kbd>
          </TooltipContent>
        </Tooltip>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button className="ml-1 flex h-8 items-center gap-2 rounded-lg pl-1 pr-1.5 transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40">
              <Avatar className="size-6">
                <AvatarFallback className="bg-primary/10 text-[11px] text-primary">
                  {initials("SmileCare Dental")}
                </AvatarFallback>
              </Avatar>
              <ChevronDown className="size-3.5 text-muted-foreground" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-64">
            <DropdownMenuLabel>
              <div className="flex flex-col">
                <span className="text-sm font-medium text-foreground">SmileCare Dental</span>
                <span className="text-xs font-normal text-muted-foreground">
                  Indiranagar, Bengaluru
                </span>
              </div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem>Account settings</DropdownMenuItem>
            <DropdownMenuItem>Team members</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="destructive">Sign out</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
