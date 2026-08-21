import uuid

import pytest

from receptionist.domain import rbac
from receptionist.domain.rbac import UserContext


def test_owner_has_full_access():
    perms = rbac.permissions_for("owner")
    assert rbac.APPOINTMENT_WRITE in perms
    assert rbac.BILLING_WRITE in perms
    assert rbac.MEMBER_REMOVE_OWNER in perms


def test_admin_lacks_billing_write():
    perms = rbac.permissions_for("admin")
    assert rbac.APPOINTMENT_WRITE in perms
    assert rbac.BILLING_WRITE not in perms
    assert rbac.MEMBER_REMOVE_OWNER not in perms


def test_staff_has_limited_write():
    perms = rbac.permissions_for("staff")
    assert rbac.APPOINTMENT_READ in perms and rbac.APPOINTMENT_WRITE in perms
    assert rbac.CUSTOMER_READ in perms and rbac.CUSTOMER_WRITE in perms
    assert rbac.CALL_READ in perms
    assert rbac.USAGE_READ not in perms
    assert rbac.BILLING_WRITE not in perms


def test_viewer_is_read_only():
    perms = rbac.permissions_for("viewer")
    assert rbac.APPOINTMENT_READ in perms
    assert rbac.USAGE_READ in perms
    assert rbac.TOOL_READ in perms
    assert rbac.APPOINTMENT_WRITE not in perms
    assert rbac.CUSTOMER_WRITE not in perms


def test_unknown_role_has_no_permissions():
    assert rbac.permissions_for("bogus") == frozenset()


def test_require_raises_for_missing_permission():
    ctx = UserContext(uuid.uuid4(), None, "viewer")
    with pytest.raises(rbac.AuthorizationError):
        rbac.require(ctx, rbac.APPOINTMENT_WRITE)


def test_require_passes_for_present_permission():
    ctx = UserContext(uuid.uuid4(), None, "staff")
    rbac.require(ctx, rbac.APPOINTMENT_WRITE)
