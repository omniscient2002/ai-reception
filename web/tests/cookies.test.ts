import { describe, expect, it } from "vitest";

import {
  authHeadersFor,
  defaultRoleFor,
  parseSession,
  serializeSession,
} from "@/lib/auth/cookies";

describe("session cookie", () => {
  it("round-trips an apikey credential", () => {
    const serialized = serializeSession({ type: "apikey", credential: "rcpt_abc" });
    expect(parseSession(serialized)).toEqual({ type: "apikey", credential: "rcpt_abc" });
  });

  it("round-trips a bearer credential with a colon in the token", () => {
    const token = "header.payload.signature";
    const serialized = serializeSession({ type: "bearer", credential: token });
    expect(parseSession(serialized)).toEqual({ type: "bearer", credential: token });
  });

  it("rejects malformed values", () => {
    expect(parseSession(undefined)).toBeNull();
    expect(parseSession("")).toBeNull();
    expect(parseSession("apikey")).toBeNull();
    expect(parseSession("nope:value")).toBeNull();
  });

  it("builds the correct auth headers", () => {
    expect(authHeadersFor({ type: "apikey", credential: "k" })).toEqual({ "X-Admin-Key": "k" });
    expect(authHeadersFor({ type: "bearer", credential: "t" })).toEqual({
      Authorization: "Bearer t",
    });
    expect(authHeadersFor(null)).toEqual({});
  });

  it("assigns the default role by credential type", () => {
    expect(defaultRoleFor("apikey")).toBe("admin");
    expect(defaultRoleFor("bearer")).toBe("viewer");
  });
});
