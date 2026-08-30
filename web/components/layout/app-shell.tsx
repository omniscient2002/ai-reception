"use client";

import { usePathname } from "next/navigation";
import { motion, MotionConfig } from "motion/react";

import { TooltipProvider } from "@/components/ui/tooltip";
import { CommandPaletteProvider } from "./command-palette";
import { Header } from "./header";
import { ReceptionistProvider } from "./receptionist-status";
import { Sidebar } from "./sidebar";

function AnimatedMain({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return (
    <motion.main
      key={pathname}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.18, ease: "easeOut" }}
      className="min-h-0 flex-1 overflow-y-auto"
    >
      {children}
    </motion.main>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const focused =
    pathname.startsWith("/onboarding") ||
    pathname.startsWith("/login") ||
    pathname.startsWith("/signup") ||
    pathname.startsWith("/forgot-password") ||
    pathname.startsWith("/reset-password");

  return (
    <ReceptionistProvider>
      <TooltipProvider>
        <CommandPaletteProvider>
          <MotionConfig reducedMotion="user">
            {focused ? (
              <div className="flex h-screen w-full overflow-hidden bg-background">
                <AnimatedMain>{children}</AnimatedMain>
              </div>
            ) : (
              <div className="flex h-screen w-full overflow-hidden bg-background">
                <Sidebar />
                <div className="flex min-w-0 flex-1 flex-col">
                  <Header />
                  <AnimatedMain>{children}</AnimatedMain>
                </div>
              </div>
            )}
          </MotionConfig>
        </CommandPaletteProvider>
      </TooltipProvider>
    </ReceptionistProvider>
  );
}
