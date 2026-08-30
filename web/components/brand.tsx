import { cn } from "@/lib/utils";

export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm",
        className,
      )}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className="size-4"
        aria-hidden="true"
      >
        <path
          d="M4 13a4 4 0 0 1 4-4h1.5a4 4 0 0 1 0 8H8a4 4 0 0 1-4-4Z"
          fill="currentColor"
          opacity="0.55"
        />
        <path
          d="M12 9h3a3 3 0 0 1 3 3v1a3 3 0 0 1-3 3h-3V9Z"
          fill="currentColor"
        />
      </svg>
    </span>
  );
}

export function Brand({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5", className)}>
      <BrandMark />
      <span className="text-[15px] font-semibold tracking-tight text-foreground">
        Receptly
      </span>
    </span>
  );
}
