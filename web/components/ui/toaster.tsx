"use client";

import { Toaster as SonnerToaster } from "sonner";

export function Toaster() {
  return (
    <SonnerToaster
      position="bottom-right"
      gap={8}
      toastOptions={{
        classNames: {
          toast:
            "!bg-card !border-border !text-foreground !shadow-pop !rounded-lg !text-sm",
          title: "!font-medium !text-foreground",
          description: "!text-muted-foreground",
        },
      }}
    />
  );
}
