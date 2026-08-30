import { ServerOff } from "lucide-react";

import { Card } from "@/components/ui/card";

export function LiveUnavailable({ title }: { title: string }) {
  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <h1 className="text-2xl font-semibold tracking-tight text-foreground">{title}</h1>
      <Card className="mt-6 max-w-lg p-6">
        <span className="flex size-10 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
          <ServerOff className="size-5" />
        </span>
        <h3 className="mt-3 text-[15px] font-semibold text-foreground">
          This capability isn&apos;t backed by the API yet
        </h3>
        <p className="mt-1 text-[13px] text-muted-foreground">
          {title} is available in demo mode. Its backend endpoints are part of an upcoming phase.
        </p>
      </Card>
    </div>
  );
}
