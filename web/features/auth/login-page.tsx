"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/lib/auth/auth-context";

function safeNextPath(next: string | null): string {
  if (!next) return "/";
  if (next.startsWith("/") && !next.startsWith("//") && !next.includes("://")) return next;
  return "/";
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login } = useAuth();
  const [type, setType] = React.useState<"apikey" | "bearer">("apikey");
  const [credential, setCredential] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!credential.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await login(type, credential);
      router.replace(safeNextPath(searchParams.get("next")));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={onSubmit} className="space-y-5">
      <div className="grid grid-cols-2 gap-2">
        {(["apikey", "bearer"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setType(t)}
            className={cn(
              "rounded-lg border px-3 py-2 text-[13px] font-medium transition-colors",
              type === t
                ? "border-primary/40 bg-primary/5 text-foreground"
                : "border-border text-muted-foreground hover:border-input",
            )}
          >
            {t === "apikey" ? "Admin API key" : "JWT token"}
          </button>
        ))}
      </div>

      <div className="space-y-1.5">
        <Label>{type === "apikey" ? "Admin API key" : "Access token"}</Label>
        <Input
          type="password"
          autoComplete="off"
          placeholder={type === "apikey" ? "rcpt_…" : "eyJ…"}
          value={credential}
          onChange={(e) => setCredential(e.target.value)}
          autoFocus
        />
      </div>

      {error && <p className="text-[13px] text-destructive">{error}</p>}

      <Button type="submit" className="w-full" disabled={submitting || !credential.trim()}>
        {submitting && <Loader2 className="size-4 animate-spin" />}
        Sign in
      </Button>
    </form>
  );
}

export function LoginPage() {
  return (
    <div className="flex min-h-full items-center justify-center px-6 py-10">
      <div className="w-full max-w-sm rounded-xl border border-border bg-card p-6 shadow-card">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <Brand />
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-foreground">
              Welcome back
            </h1>
            <p className="mt-1 text-[13px] text-muted-foreground">
              Sign in to your receptionist workspace.
            </p>
          </div>
        </div>
        <Suspense fallback={null}>
          <LoginForm />
        </Suspense>
      </div>
    </div>
  );
}
