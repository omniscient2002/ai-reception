export const SESSION_COOKIE = "receptly_session";

export type AuthType = "apikey" | "bearer";

export interface SessionCredential {
  type: AuthType;
  credential: string;
}

export function serializeSession(session: SessionCredential): string {
  return `${session.type}:${session.credential}`;
}

export function parseSession(value: string | undefined): SessionCredential | null {
  if (!value) return null;
  const idx = value.indexOf(":");
  if (idx <= 0) return null;
  const type = value.slice(0, idx);
  const credential = value.slice(idx + 1);
  if (type !== "apikey" && type !== "bearer") return null;
  if (!credential) return null;
  return { type, credential };
}

export function authHeadersFor(session: SessionCredential | null): Record<string, string> {
  if (!session) return {};
  if (session.type === "apikey") return { "X-Admin-Key": session.credential };
  return { Authorization: `Bearer ${session.credential}` };
}

/** API keys act as the `admin` role server-side; JWT roles come from the
 * backend membership and are unknown to the client until a /me endpoint exists. */
export function defaultRoleFor(type: AuthType): "admin" | "viewer" {
  return type === "apikey" ? "admin" : "viewer";
}
