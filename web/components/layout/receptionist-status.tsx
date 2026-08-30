"use client";

import * as React from "react";
import type { ReceptionistStatus } from "@/lib/types";

interface ReceptionistContextValue {
  status: ReceptionistStatus;
  transitioning: boolean;
  setStatus: (next: ReceptionistStatus) => void;
}

const ReceptionistContext = React.createContext<ReceptionistContextValue | null>(
  null,
);

export function ReceptionistProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [status, setStatusState] = React.useState<ReceptionistStatus>("live");
  const [transitioning, setTransitioning] = React.useState(false);

  const setStatus = React.useCallback((next: ReceptionistStatus) => {
    setTransitioning(true);
    window.setTimeout(() => {
      setStatusState(next);
      setTransitioning(false);
    }, 500);
  }, []);

  const value = React.useMemo(
    () => ({ status, transitioning, setStatus }),
    [status, transitioning, setStatus],
  );

  return (
    <ReceptionistContext.Provider value={value}>
      {children}
    </ReceptionistContext.Provider>
  );
}

export function useReceptionist() {
  const ctx = React.useContext(ReceptionistContext);
  if (!ctx) {
    throw new Error("useReceptionist must be used within ReceptionistProvider");
  }
  return ctx;
}
