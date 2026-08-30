export const PERMISSIONS = [
  "billing:write",
  "integration:write",
  "member:manage",
  "member:remove_owner",
  "policy:publish",
  "appointment:read",
  "appointment:write",
  "customer:read",
  "customer:write",
  "call:read",
  "calendar:read",
  "usage:read",
  "tool:read",
  "dsr:write",
] as const;

export type Permission = (typeof PERMISSIONS)[number];

export type Role = "owner" | "admin" | "staff" | "viewer";

const ALL = new Set<Permission>(PERMISSIONS);
const READ_ONLY = new Set<Permission>(
  PERMISSIONS.filter((p) => p.endsWith(":read")),
);

const ROLE_PERMISSIONS: Record<Role, ReadonlySet<Permission>> = {
  owner: ALL,
  admin: new Set<Permission>(
    PERMISSIONS.filter((p) => p !== "billing:write" && p !== "member:remove_owner"),
  ),
  staff: new Set<Permission>([
    "appointment:read",
    "appointment:write",
    "customer:read",
    "customer:write",
    "call:read",
    "calendar:read",
  ]),
  viewer: READ_ONLY,
};

export function permissionsFor(role: string): ReadonlySet<Permission> {
  return ROLE_PERMISSIONS[role as Role] ?? new Set<Permission>();
}

export function hasPermission(role: string, permission: Permission): boolean {
  return permissionsFor(role).has(permission);
}

export function can(role: string | null | undefined, permission: Permission): boolean {
  if (!role) return false;
  return hasPermission(role, permission);
}
