"use client";

import * as React from "react";

import { can as canCheck, type Permission } from "@/lib/auth/permissions";

interface Session {
  authenticated: boolean;
  role: string | null;
  authType?: "apikey" | "bearer";
}

interface AuthContextValue {
  session: Session;
  loading: boolean;
  login: (type: "apikey" | "bearer", credential: string) => Promise<void>;
  logout: () => Promise<void>;
  can: (permission: Permission) => boolean;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

async function fetchSession(): Promise<Session> {
  const res = await fetch("/api/auth/session", { cache: "no-store" });
  if (!res.ok) return { authenticated: false, role: null };
  return res.json();
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = React.useState<Session>({
    authenticated: false,
    role: null,
  });
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    let active = true;
    fetchSession().then((s) => {
      if (active) {
        setSession(s);
        setLoading(false);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const login = React.useCallback(async (type: "apikey" | "bearer", credential: string) => {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type, credential }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { title?: string } | null;
      throw new Error(body?.title ?? "Sign in failed");
    }
    setSession(await fetchSession());
  }, []);

  const logout = React.useCallback(async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    setSession({ authenticated: false, role: null });
  }, []);

  const can = React.useCallback(
    (permission: Permission) => canCheck(session.role, permission),
    [session.role],
  );

  const value = React.useMemo(
    () => ({ session, loading, login, logout, can }),
    [session, loading, login, logout, can],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
