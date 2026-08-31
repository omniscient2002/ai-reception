"""RBAC model (doc 09 §26.1). Pure domain: roles -> permission sets.

Checks are enforced in the application layer per use case via require();
controllers only resolve identity, they never decide permissions.
"""
import uuid
from dataclasses import dataclass

BILLING_WRITE = "billing:write"
INTEGRATION_WRITE = "integration:write"
MEMBER_MANAGE = "member:manage"
MEMBER_REMOVE_OWNER = "member:remove_owner"
POLICY_PUBLISH = "policy:publish"
RECEPTIONIST_TEST = "receptionist:test"
APPOINTMENT_READ = "appointment:read"
APPOINTMENT_WRITE = "appointment:write"
CUSTOMER_READ = "customer:read"
CUSTOMER_WRITE = "customer:write"
CALL_READ = "call:read"
CALENDAR_READ = "calendar:read"
USAGE_READ = "usage:read"
TOOL_READ = "tool:read"
DSR_WRITE = "dsr:write"

ALL_PERMISSIONS = frozenset({
    BILLING_WRITE, INTEGRATION_WRITE, MEMBER_MANAGE, MEMBER_REMOVE_OWNER,
    POLICY_PUBLISH, RECEPTIONIST_TEST, APPOINTMENT_READ, APPOINTMENT_WRITE,
    CUSTOMER_READ, CUSTOMER_WRITE, CALL_READ, CALENDAR_READ, USAGE_READ,
    TOOL_READ, DSR_WRITE,
})

_READ_PERMISSIONS = frozenset(p for p in ALL_PERMISSIONS if p.endswith(":read"))

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": ALL_PERMISSIONS,
    "admin": ALL_PERMISSIONS - {BILLING_WRITE, MEMBER_REMOVE_OWNER},
    "staff": frozenset({
        APPOINTMENT_READ, APPOINTMENT_WRITE, CUSTOMER_READ, CUSTOMER_WRITE,
        CALL_READ, CALENDAR_READ,
    }),
    "viewer": _READ_PERMISSIONS,
}


class AuthorizationError(Exception):
    def __init__(self, role: str, permission: str) -> None:
        super().__init__(f"role '{role}' lacks permission '{permission}'")
        self.role = role
        self.permission = permission


@dataclass(frozen=True)
class UserContext:
    tenant_id: uuid.UUID
    user_id: uuid.UUID | None
    role: str


def permissions_for(role: str) -> frozenset[str]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


def require(ctx: UserContext, permission: str) -> None:
    if not has_permission(ctx.role, permission):
        raise AuthorizationError(ctx.role, permission)
