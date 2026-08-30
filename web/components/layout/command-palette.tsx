"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { LayoutDashboard, Search, TestTube, Headset } from "lucide-react";

import { primaryNav, secondaryNav } from "@/lib/nav";
import { calls } from "@/lib/api/mock";
import { formatPhone } from "@/lib/format";
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "@/components/ui/command";
import { Kbd } from "@/components/ui/kbd";

interface CommandPaletteContextValue {
  open: () => void;
}

const CommandPaletteContext = React.createContext<CommandPaletteContextValue | null>(
  null,
);

export function useCommandPalette() {
  const ctx = React.useContext(CommandPaletteContext);
  if (!ctx) throw new Error("useCommandPalette outside provider");
  return ctx;
}

const actions = [
  { id: "action-open-receptionist", label: "Open receptionist", icon: Headset, href: "/receptionist" },
  { id: "action-test-receptionist", label: "Test receptionist", icon: TestTube, href: "/receptionist" },
];

export function CommandPaletteProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");

  React.useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setOpen((o) => !o);
      }
      if (e.key === "?" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        const target = e.target as HTMLElement | null;
        if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) {
          return;
        }
        e.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener("keydown", down);
    return () => document.removeEventListener("keydown", down);
  }, []);

  const run = (href: string) => {
    setOpen(false);
    router.push(href);
  };

  const q = query.trim().toLowerCase();
  const pages = [...primaryNav, ...secondaryNav]
    .flatMap((s) => s.items)
    .filter((i) => !q || i.title.toLowerCase().includes(q));
  const matchedCalls = calls
    .filter((c) => !q || c.callerName.toLowerCase().includes(q) || c.callerPhone.includes(q))
    .slice(0, 5);
  const customers = Array.from(
    new Map(
      calls
        .filter((c) => c.customer)
        .map((c) => [c.customer!.name, c.customer!] as const),
    ).values(),
  ).filter((c) => !q || c.name.toLowerCase().includes(q)).slice(0, 5);
  const matchedActions = actions.filter((a) => !q || a.label.toLowerCase().includes(q));

  return (
    <CommandPaletteContext.Provider value={{ open: () => setOpen(true) }}>
      {children}
      <CommandDialog open={open} onOpenChange={setOpen}>
        <div className="fixed inset-0 z-50 flex items-start justify-center bg-foreground/20 pt-[18vh] backdrop-blur-[2px]">
          <div className="w-full max-w-lg overflow-hidden rounded-xl border border-border bg-popover shadow-pop">
            <Command
              loop
              shouldFilter={false}
              onKeyDown={(e) => {
                if (e.key === "Escape") setOpen(false);
              }}
            >
              <CommandInput
                placeholder="Search calls, customers, pages…"
                value={query}
                onValueChange={setQuery}
              />
              <CommandList>
                <CommandEmpty>No results for “{query}”.</CommandEmpty>

                {pages.length > 0 && (
                  <CommandGroup heading="Pages">
                    {pages.map((p) => (
                      <CommandItem
                        key={p.href}
                        value={p.title}
                        onSelect={() => run(p.href)}
                      >
                        <p.icon className="size-4 text-muted-foreground" />
                        <span>{p.title}</span>
                        {p.shortcut && <CommandShortcut>{p.shortcut}</CommandShortcut>}
                      </CommandItem>
                    ))}
                  </CommandGroup>
                )}

                {matchedActions.length > 0 && (
                  <CommandGroup heading="Actions">
                    {matchedActions.map((a) => (
                      <CommandItem key={a.id} value={a.label} onSelect={() => run(a.href)}>
                        <a.icon className="size-4 text-muted-foreground" />
                        <span>{a.label}</span>
                      </CommandItem>
                    ))}
                  </CommandGroup>
                )}

                {matchedCalls.length > 0 && (
                  <CommandGroup heading="Calls">
                    {matchedCalls.map((c) => (
                      <CommandItem
                        key={c.id}
                        value={`call ${c.callerName} ${c.callerPhone}`}
                        onSelect={() => run(`/calls?call=${c.id}`)}
                      >
                        <LayoutDashboard className="size-4 text-muted-foreground" />
                        <span>{c.callerName}</span>
                        <span className="ml-auto text-xs text-muted-foreground">
                          {c.intent}
                        </span>
                      </CommandItem>
                    ))}
                  </CommandGroup>
                )}

                {customers.length > 0 && (
                  <CommandGroup heading="Customers">
                    {customers.map((c) => (
                      <CommandItem
                        key={c.id}
                        value={`customer ${c.name} ${c.phone}`}
                        onSelect={() => run("/customers")}
                      >
                        <span className="flex size-4 items-center justify-center rounded-full bg-secondary text-[9px] font-semibold text-secondary-foreground">
                          {c.name.charAt(0)}
                        </span>
                        <span>{c.name}</span>
                        <span className="ml-auto text-xs text-muted-foreground">
                          {formatPhone(c.phone)}
                        </span>
                      </CommandItem>
                    ))}
                  </CommandGroup>
                )}
              </CommandList>

              <div className="flex items-center gap-3 border-t border-border px-3 py-2 text-[11px] text-muted-foreground">
                <span className="flex items-center gap-1">
                  <Kbd>↑</Kbd>
                  <Kbd>↓</Kbd> navigate
                </span>
                <span className="flex items-center gap-1">
                  <Kbd>↵</Kbd> open
                </span>
                <span className="flex items-center gap-1">
                  <Kbd>esc</Kbd> close
                </span>
                <span className="ml-auto flex items-center gap-1 text-muted-foreground/70">
                  <Search className="size-3" /> Receptly search
                </span>
              </div>
            </Command>
          </div>
        </div>
      </CommandDialog>
    </CommandPaletteContext.Provider>
  );
}
