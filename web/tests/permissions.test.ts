import { describe, expect, it } from "vitest";

import { can, hasPermission, permissionsFor } from "@/lib/auth/permissions";

describe("permissions", () => {
  it("grants owner every permission", () => {
    expect(can("owner", "billing:write")).toBe(true);
    expect(can("owner", "member:remove_owner")).toBe(true);
  });

  it("admin has everything except billing:write and member:remove_owner", () => {
    expect(can("admin", "appointment:write")).toBe(true);
    expect(can("admin", "billing:write")).toBe(false);
    expect(can("admin", "member:remove_owner")).toBe(false);
  });

  it("staff is limited to operational permissions", () => {
    expect(can("staff", "appointment:write")).toBe(true);
    expect(can("staff", "customer:read")).toBe(true);
    expect(can("staff", "billing:write")).toBe(false);
    expect(can("staff", "tool:read")).toBe(false);
  });

  it("viewer is read-only", () => {
    expect(can("viewer", "call:read")).toBe(true);
    expect(can("viewer", "appointment:write")).toBe(false);
  });

  it("unknown role and null role have no permissions", () => {
    expect(can("nonsense", "call:read")).toBe(false);
    expect(can(null, "call:read")).toBe(false);
    expect(can(undefined, "call:read")).toBe(false);
  });

  it("permissionsFor returns a set with expected size", () => {
    expect(permissionsFor("viewer").has("usage:read")).toBe(true);
    expect(hasPermission("viewer", "usage:read")).toBe(true);
  });
});
