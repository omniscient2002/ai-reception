import uuid
from dataclasses import dataclass
from typing import Any, NoReturn

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select

from receptionist.api.deps import rate_limiter_dependency, session_factory, settings_dependency
from receptionist.application.api_key_service import verify_api_key
from receptionist.application.security_events import record_security_event
from receptionist.composition import build_identity_provider
from receptionist.config import Settings
from receptionist.infrastructure.db.models import Membership, User
from receptionist.ports.identity import IdentityError

API_KEY_ROLE = "admin"


@dataclass(frozen=True)
class CallerContext:
    tenant_id: uuid.UUID
    role: str
    actor: str
    user_id: uuid.UUID | None = None


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _fail(kind: str, *, source_ip: str, detail: dict[str, Any],
                status_code: int, message: str) -> NoReturn:
    async with session_factory()() as session:
        record_security_event(session, kind=kind, source_ip=source_ip, detail=detail)
        await session.commit()
    raise HTTPException(status_code=status_code, detail=message)


async def authenticate_request(
    request: Request,
    x_admin_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    x_tenant_id: uuid.UUID | None = Header(default=None),
    settings: Settings = Depends(settings_dependency),
) -> CallerContext:
    """Resolve the caller and their tenant server-side (doc 09 §25, §12.2).

    Two planes:
    - API key (X-Admin-Key): machine clients; tenant comes from the key row.
    - Bearer JWT (Authorization): dashboard users; tenant comes from verified
      memberships. X-Tenant-Id is only a selector — it must match a real
      membership and is never trusted on its own.
    """
    ip = client_ip(request)
    limiter = rate_limiter_dependency()
    try:
        allowed = await limiter.allow("admin", ip, settings.admin_rate_limit_per_minute)
    finally:
        await limiter._redis.close()
    if not allowed:
        raise HTTPException(status_code=429, detail="rate limit exceeded")

    if x_admin_key:
        async with session_factory()() as session:
            key = await verify_api_key(session, x_admin_key)
        if key is None:
            await _fail(
                "admin_auth_failure", source_ip=ip,
                detail={"path": str(request.url.path), "key_prefix": x_admin_key[:12]},
                status_code=401, message="unauthorized",
            )
        return CallerContext(tenant_id=key.tenant_id, role=API_KEY_ROLE, actor=f"api_key:{key.key_prefix}")

    if authorization and authorization.lower().startswith("bearer "):
        provider = build_identity_provider(settings)
        if provider is None:
            await _fail(
                "jwt_auth_failure", source_ip=ip,
                detail={"reason": "identity plane disabled"}, status_code=401,
                message="unauthorized",
            )
        token = authorization[7:].strip()
        try:
            claims = await provider.verify_access_token(token)
        except IdentityError:
            await _fail(
                "jwt_auth_failure", source_ip=ip,
                detail={"path": str(request.url.path)}, status_code=401,
                message="unauthorized",
            )

        async with session_factory()() as session:
            user = (await session.execute(select(User).where(
                User.subject == claims.subject, User.status == "active",
            ))).scalars().first()
            if user is None:
                await _fail(
                    "authz_no_user", source_ip=ip,
                    detail={"subject": claims.subject}, status_code=403,
                    message="no account for this identity",
                )
            memberships = (await session.execute(select(Membership).where(
                Membership.user_id == user.id, Membership.status == "active",
            ))).scalars().all()
            if not memberships:
                await _fail(
                    "authz_no_membership", source_ip=ip,
                    detail={"subject": claims.subject}, status_code=403,
                    message="no tenant membership",
                )
            if x_tenant_id is not None:
                chosen = next((m for m in memberships if m.tenant_id == x_tenant_id), None)
                if chosen is None:
                    await _fail(
                        "authz_tenant_mismatch", source_ip=ip,
                        detail={"subject": claims.subject, "tenant_id": str(x_tenant_id)},
                        status_code=403, message="not a member of this tenant",
                    )
            elif len(memberships) == 1:
                chosen = memberships[0]
            else:
                raise HTTPException(status_code=400, detail="X-Tenant-Id header required")
        return CallerContext(
            tenant_id=chosen.tenant_id, role=chosen.role,
            actor=f"user:{claims.subject}", user_id=user.id,
        )

    raise HTTPException(status_code=401, detail="unauthorized")
